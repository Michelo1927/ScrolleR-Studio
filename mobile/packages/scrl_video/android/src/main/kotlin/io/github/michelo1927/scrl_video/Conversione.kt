package io.github.michelo1927.scrl_video

import java.nio.ByteBuffer
import java.util.concurrent.Callable
import java.util.concurrent.ExecutionException
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors
import kotlin.math.min

/** Un piano di un'immagine YUV: byte e passo tra le righe e tra i punti. */
class Piano<T>(val dati: T, val passoRiga: Int, val passoPunto: Int)

/** Coefficienti YUV → RGB. */
class Coeff(val r: Float, val gU: Float, val gV: Float, val b: Float)

/**
 * Conversioni di colore dei fotogrammi, divise in fasce di righe su più core: un fotogramma 1080×1920 sono due
 * milioni di punti, e su un core solo era la parte più lenta dell'MP4. Il risultato non dipende da quante
 * fasce si usano. Niente classi di Android qui: si prova anche sul computer.
 */
object Conversione {
    private val FASCE = min(4, Runtime.getRuntime().availableProcessors()).coerceAtLeast(1)

    // Thread leggeri che restano pronti tra un fotogramma e l'altro e non tengono viva l'app
    private val esecutore: ExecutorService by lazy {
        Executors.newFixedThreadPool(maxOf(1, FASCE - 1)) { r -> Thread(r, "conversione-video").apply { isDaemon = true } }
    }

    /** [lavoro] su tutte le righe da 0 a [righe], in fasce contemporanee; torna quando sono finite tutte. */
    fun perFasce(righe: Int, lavoro: (Int, Int) -> Unit) {
        val n = min(FASCE, righe / 16).coerceAtLeast(1)
        val altre = (1 until n).map { i -> esecutore.submit(Callable { lavoro(righe * i / n, righe * (i + 1) / n) }) }
        var errore: Throwable? = null
        try {
            lavoro(0, righe / n)
        } catch (t: Throwable) {
            errore = t
        }
        // Si aspettano comunque tutte: scrivono in memoria che chi chiama sta per liberare
        for (f in altre) {
            try {
                f.get()
            } catch (e: ExecutionException) {
                errore = errore ?: e.cause ?: e
            }
        }
        errore?.let { throw it }
    }

    private fun limita(x: Float): Byte {
        val i = (x + 0.5f).toInt()
        return (if (i < 0) 0 else if (i > 255) 255 else i).toByte()
    }

    /**
     * YUV 4:2:0 → RGBA alla misura [ow] × [oh], con la rotazione del video (campionamento al punto più vicino).
     * [sinistra], [alto], [cw], [ch]: la parte visibile dell'immagine codificata. [pieno]: gamma 0–255.
     */
    fun rgbaDaYuv(
        y: Piano<ByteArray>, u: Piano<ByteArray>, v: Piano<ByteArray>,
        sinistra: Int, alto: Int, cw: Int, ch: Int,
        rotazione: Int, ow: Int, oh: Int, coeff: Coeff, pieno: Boolean,
    ): ByteArray {
        val girato = rotazione % 180 != 0
        val vistoW = if (girato) ch else cw
        val vistoH = if (girato) cw else ch
        // Il punto codificato dipende dalla colonna e dalla riga d'uscita separatamente: la posizione nei piani è
        // la somma di un pezzo per colonna e di uno per riga, calcolati una volta sola
        val colY = IntArray(ow)
        val colU = IntArray(ow)
        val colV = IntArray(ow)
        for (ox in 0 until ow) {
            val dx = min(vistoW - 1, ((ox + 0.5) * vistoW / ow).toInt())
            if (girato) {
                val py = alto + (if (rotazione == 90) ch - 1 - dx else dx)
                colY[ox] = py * y.passoRiga
                colU[ox] = (py / 2) * u.passoRiga
                colV[ox] = (py / 2) * v.passoRiga
            } else {
                val px = sinistra + (if (rotazione == 180) cw - 1 - dx else dx)
                colY[ox] = px * y.passoPunto
                colU[ox] = (px / 2) * u.passoPunto
                colV[ox] = (px / 2) * v.passoPunto
            }
        }
        val rigY = IntArray(oh)
        val rigU = IntArray(oh)
        val rigV = IntArray(oh)
        for (oy in 0 until oh) {
            val dy = min(vistoH - 1, ((oy + 0.5) * vistoH / oh).toInt())
            if (girato) {
                val px = sinistra + (if (rotazione == 270) cw - 1 - dy else dy)
                rigY[oy] = px * y.passoPunto
                rigU[oy] = (px / 2) * u.passoPunto
                rigV[oy] = (px / 2) * v.passoPunto
            } else {
                val py = alto + (if (rotazione == 180) ch - 1 - dy else dy)
                rigY[oy] = py * y.passoRiga
                rigU[oy] = (py / 2) * u.passoRiga
                rigV[oy] = (py / 2) * v.passoRiga
            }
        }
        // Un valore per ogni byte possibile, invece delle moltiplicazioni per ogni punto
        val luce = FloatArray(256) { if (pieno) it.toFloat() else (it.toFloat() - 16f) * (255f / 219f) }
        val croma = FloatArray(256) { val c = it.toFloat() - 128f; if (pieno) c else c * (255f / 224f) }
        val rV = FloatArray(256) { coeff.r * croma[it] }
        val gU = FloatArray(256) { coeff.gU * croma[it] }
        val gV = FloatArray(256) { coeff.gV * croma[it] }
        val bU = FloatArray(256) { coeff.b * croma[it] }
        val dY = y.dati
        val dU = u.dati
        val dV = v.dati
        val out = ByteArray(ow * oh * 4)
        perFasce(oh) { da, a ->
            var o = da * ow * 4
            for (oy in da until a) {
                val bY = rigY[oy]
                val bUu = rigU[oy]
                val bVv = rigV[oy]
                for (ox in 0 until ow) {
                    val yy = luce[dY[bY + colY[ox]].toInt() and 0xFF]
                    val uu = dU[bUu + colU[ox]].toInt() and 0xFF
                    val vv = dV[bVv + colV[ox]].toInt() and 0xFF
                    out[o] = limita(yy + rV[vv])
                    out[o + 1] = limita(yy - gU[uu] - gV[vv])
                    out[o + 2] = limita(yy + bU[uu])
                    out[o + 3] = 0xFF.toByte()
                    o += 4
                }
            }
        }
        return out
    }

    /** RGBA → YUV 4:2:0 BT.709 a gamma limitata, sui piani del codificatore (I420 o NV12). */
    fun yuvDaRgba(rgba: ByteArray, w: Int, h: Int, y: Piano<ByteBuffer>, u: Piano<ByteBuffer>, v: Piano<ByteBuffer>) {
        perFasce(h) { da, a ->
            val buf = y.dati.duplicate() // La posizione del buffer è di chi scrive: una copia per fascia
            val riga = ByteArray(w)
            for (r0 in da until a) {
                var s = r0 * w * 4
                for (x in 0 until w) {
                    val r = rgba[s].toInt() and 0xFF
                    val g = rgba[s + 1].toInt() and 0xFF
                    val b = rgba[s + 2].toInt() and 0xFF
                    riga[x] = (((47 * r + 157 * g + 16 * b + 128) shr 8) + 16).toByte()
                    s += 4
                }
                buf.position(r0 * y.passoRiga)
                buf.put(riga, 0, w)
            }
        }
        val cw = w / 2
        val lunga = w * 4
        perFasce(h / 2) { da, a ->
            val bU = u.dati.duplicate()
            val bV = v.dati.duplicate()
            val rigaU = ByteArray(cw)
            val rigaV = ByteArray(cw)
            for (cy in da until a) {
                var s = cy * 2 * lunga
                for (cx in 0 until cw) {
                    // Media del blocco 2×2
                    val t = s + lunga
                    val r = ((rgba[s].toInt() and 0xFF) + (rgba[s + 4].toInt() and 0xFF) +
                        (rgba[t].toInt() and 0xFF) + (rgba[t + 4].toInt() and 0xFF) + 2) shr 2
                    val g = ((rgba[s + 1].toInt() and 0xFF) + (rgba[s + 5].toInt() and 0xFF) +
                        (rgba[t + 1].toInt() and 0xFF) + (rgba[t + 5].toInt() and 0xFF) + 2) shr 2
                    val b = ((rgba[s + 2].toInt() and 0xFF) + (rgba[s + 6].toInt() and 0xFF) +
                        (rgba[t + 2].toInt() and 0xFF) + (rgba[t + 6].toInt() and 0xFF) + 2) shr 2
                    rigaU[cx] = (((-26 * r - 87 * g + 112 * b + 128) shr 8) + 128).toByte()
                    rigaV[cx] = (((112 * r - 102 * g - 10 * b + 128) shr 8) + 128).toByte()
                    s += 8
                }
                scriviRigaCroma(bU, cy * u.passoRiga, u.passoPunto, rigaU)
                scriviRigaCroma(bV, cy * v.passoRiga, v.passoPunto, rigaV)
            }
        }
    }

    private fun scriviRigaCroma(buf: ByteBuffer, inizio: Int, passo: Int, riga: ByteArray) {
        if (passo == 1) {
            buf.position(inizio)
            buf.put(riga)
        } else {
            for (x in riga.indices) buf.put(inizio + x * passo, riga[x])
        }
    }
}
