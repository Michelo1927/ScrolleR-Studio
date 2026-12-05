/// Generatore di numeri casuali identico a `random.Random` di Python (Mersenne Twister MT19937).
///
/// Serve a Polaroid: con lo stesso `layout_seed` le due app devono inclinare e spostare le foto
/// allo stesso modo. Semina da intero come `random.seed(int)` (chiave = blocchi da 32 bit di |seme|).
library;

import 'dart:convert';

import 'sha512.dart';

class PyRandom {
  static const int _n = 624;
  static const int _m = 397;
  static const int _mask32 = 0xFFFFFFFF;

  final List<int> _mt = List<int>.filled(_n, 0);
  int _mti = _n + 1;

  PyRandom(int seme) {
    seed(seme);
  }

  /// `random.Random("testo")`: semina da un testo, come fa il desktop per il caso di ogni pagina.
  PyRandom.fromString(String seme) {
    seedString(seme);
  }

  /// `random.seed(testo)` (versione 2): l'intero big endian dei byte UTF-8 del testo seguiti dal loro SHA-512,
  /// poi diviso in blocchi da 32 bit partendo dai meno significativi.
  void seedString(String seme) {
    final byte = utf8.encode(seme);
    final tutti = [...byte, ...sha512(byte)];
    final chiave = <int>[];
    for (var fine = tutti.length; fine > 0; fine -= 4) {
      var v = 0;
      for (var i = fine - 4 < 0 ? 0 : fine - 4; i < fine; i++) {
        v = (v << 8) | tutti[i];
      }
      chiave.add(v);
    }
    // Gli zeri in testa non contano nell'intero di Python
    while (chiave.length > 1 && chiave.last == 0) {
      chiave.removeLast();
    }
    _initByArray(chiave);
  }

  /// `random.seed(seme)` con un intero.
  void seed(int seme) {
    var v = seme.abs();
    final chiave = <int>[];
    if (v == 0) {
      chiave.add(0);
    } else {
      while (v > 0) {
        chiave.add(v & _mask32);
        v >>= 32;
      }
    }
    _initByArray(chiave);
  }

  void _initGenrand(int s) {
    _mt[0] = s & _mask32;
    for (var i = 1; i < _n; i++) {
      final prev = _mt[i - 1];
      _mt[i] = (1812433253 * (prev ^ (prev >> 30)) + i) & _mask32;
    }
    _mti = _n;
  }

  void _initByArray(List<int> chiave) {
    _initGenrand(19650218);
    var i = 1;
    var j = 0;
    final len = chiave.length;
    var k = _n > len ? _n : len;
    for (; k > 0; k--) {
      final prev = _mt[i - 1];
      _mt[i] =
          ((_mt[i] ^ (((prev ^ (prev >> 30)) * 1664525) & _mask32)) +
              chiave[j] +
              j) &
          _mask32;
      i++;
      j++;
      if (i >= _n) {
        _mt[0] = _mt[_n - 1];
        i = 1;
      }
      if (j >= len) j = 0;
    }
    for (k = _n - 1; k > 0; k--) {
      final prev = _mt[i - 1];
      _mt[i] =
          ((_mt[i] ^ (((prev ^ (prev >> 30)) * 1566083941) & _mask32)) - i) &
          _mask32;
      i++;
      if (i >= _n) {
        _mt[0] = _mt[_n - 1];
        i = 1;
      }
    }
    _mt[0] = 0x80000000;
  }

  /// Un intero da 32 bit (`genrand_uint32`).
  int _genrand() {
    if (_mti >= _n) {
      int y;
      var kk = 0;
      for (; kk < _n - _m; kk++) {
        y = (_mt[kk] & 0x80000000) | (_mt[kk + 1] & 0x7FFFFFFF);
        _mt[kk] = _mt[kk + _m] ^ (y >> 1) ^ ((y & 1) != 0 ? 0x9908B0DF : 0);
      }
      for (; kk < _n - 1; kk++) {
        y = (_mt[kk] & 0x80000000) | (_mt[kk + 1] & 0x7FFFFFFF);
        _mt[kk] =
            _mt[kk + (_m - _n)] ^ (y >> 1) ^ ((y & 1) != 0 ? 0x9908B0DF : 0);
      }
      y = (_mt[_n - 1] & 0x80000000) | (_mt[0] & 0x7FFFFFFF);
      _mt[_n - 1] = _mt[_m - 1] ^ (y >> 1) ^ ((y & 1) != 0 ? 0x9908B0DF : 0);
      _mti = 0;
    }
    var y = _mt[_mti++];
    y ^= y >> 11;
    y ^= (y << 7) & 0x9D2C5680;
    y ^= (y << 15) & 0xEFC60000;
    y ^= y >> 18;
    return y & _mask32;
  }

  /// `random.random()`: float in [0, 1) con 53 bit.
  double random() {
    final a = _genrand() >> 5;
    final b = _genrand() >> 6;
    return (a * 67108864.0 + b) * (1.0 / 9007199254740992.0);
  }

  /// `random.uniform(a, b)`.
  double uniform(double a, double b) => a + (b - a) * random();

  /// `random.getrandbits(k)` per 0 < k ≤ 32.
  int getrandbits(int k) {
    RangeError.checkValueInInterval(k, 1, 32, 'k');
    return _genrand() >> (32 - k);
  }

  /// `random.randbytes(n)` = `getrandbits(n * 8).to_bytes(n, "little")`: parole di 32 bit in fila,
  /// ognuna in little endian; l'ultima, se incompleta, tiene i bit alti (come `getrandbits` di CPython).
  List<int> randbytes(int n) {
    final out = <int>[];
    var k = n * 8;
    while (k > 0) {
      var r = _genrand();
      if (k < 32) r >>= 32 - k;
      for (var b = 0; b < 4 && out.length < n; b++) {
        out.add((r >> (8 * b)) & 0xFF);
      }
      k -= 32;
    }
    return out;
  }

  /// `random.randrange(n)` (con `_randbelow`, per n ≤ 2^32).
  int randrange(int n) {
    if (n <= 0) throw ArgumentError.value(n, 'n', 'deve essere positivo');
    final k = n.bitLength;
    var r = getrandbits(k);
    while (r >= n) {
      r = getrandbits(k);
    }
    return r;
  }

  /// `random.sample(popolazione, k)` per popolazioni piccole (al più 21 elementi, come il ramo `pool` di
  /// CPython, l'unico che serve al motore): `_randbelow(n - i)` e il posto liberato riempito dall'ultimo.
  List<T> sample<T>(List<T> popolazione, int k) {
    final n = popolazione.length;
    if (k < 0 || k > n) {
      throw ArgumentError.value(
        k,
        'k',
        'campione più grande della popolazione',
      );
    }
    if (n > 21) {
      throw UnsupportedError('sample: popolazione oltre 21 elementi');
    }
    final pool = List<T>.of(popolazione);
    final out = <T>[];
    for (var i = 0; i < k; i++) {
      final j = randrange(n - i);
      out.add(pool[j]);
      pool[j] = pool[n - i - 1];
    }
    return out;
  }

  /// `random.shuffle(lista)` (Fisher–Yates dall'ultimo elemento, come Python).
  void shuffle<T>(List<T> lista) {
    for (var i = lista.length - 1; i > 0; i--) {
      final j = randrange(i + 1);
      final t = lista[i];
      lista[i] = lista[j];
      lista[j] = t;
    }
  }
}
