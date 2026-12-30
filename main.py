"""Avvia ScrolleR Studio (equivale a: python -m scrollr). Con «mcp» avvia il collegamento per gli assistenti AI."""
import sys

if __name__ == "__main__":
    if sys.argv[1:] == ["mcp"]:  # ASSISTANT_COMMAND: qui non si importa niente dell'app, il collegamento parte prima
        from mcp_server import main
    else:
        from scrollr.__main__ import main
    main()
