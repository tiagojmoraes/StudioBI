import argparse
from pathlib import Path

from layout_workbench import (
    LAYOUTS,
    PALETTES,
    PATTERNS,
    apply_design,
    create_backup,
    default_pbip_path,
    resolve_pbip_report,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Aplicar um design ao relatório PBIR.")
    parser.add_argument(
        "--report-dir",
        type=Path,
        help="Pasta do relatório PBIR. Por padrão, usa o projeto Dash_Import.",
    )
    parser.add_argument("--pbip", type=Path, help="Arquivo .pbip usado para localizar o relatório.")
    parser.add_argument("--palette", choices=PALETTES, default="azul_executivo")
    parser.add_argument("--layout", choices=LAYOUTS, default="executivo")
    parser.add_argument("--pattern", choices=PATTERNS, default="faixa_executiva")
    parser.add_argument("--margin", type=int, default=24)
    parser.add_argument("--gap", type=int, default=14)
    parser.add_argument("--accent", help="Cor de destaque em hexadecimal #RRGGBB.")
    parser.add_argument("--title", help="Título opcional para a faixa do relatório.")
    args = parser.parse_args()

    report_dir = (
        resolve_pbip_report(args.pbip)
        if args.pbip
        else args.report_dir or resolve_pbip_report(default_pbip_path())
    )
    backup_path = create_backup(report_dir)
    print(f"Backup criado: {backup_path}")
    print(
        apply_design(
            report_dir,
            args.palette,
            args.layout,
            args.pattern,
            args.margin,
            args.gap,
            accent_color=args.accent,
            title=args.title,
        )
    )


if __name__ == "__main__":
    main()
