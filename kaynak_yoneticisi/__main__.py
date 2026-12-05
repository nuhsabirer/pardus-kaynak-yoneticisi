"""Giriş noktası: `python3 -m kaynak_yoneticisi` arayüzü, `... cli ...` sınır komutlarını,
`... profil ...` profil komutlarını açar."""

import sys


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "cli":
        from kaynak_yoneticisi import cli

        return cli.main(sys.argv[2:])
    if len(sys.argv) > 1 and sys.argv[1] in ("profil", "profile"):
        from kaynak_yoneticisi import profile_cli

        return profile_cli.main(sys.argv[2:])

    from kaynak_yoneticisi.ui.app import run

    return run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
