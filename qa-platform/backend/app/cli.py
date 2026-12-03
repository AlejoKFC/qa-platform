"""Comandos de administración. Uso: python -m app.cli <comando> --help"""

import argparse
import getpass
import json
import sys
from pathlib import Path

from app.ai.providers import get_provider
from app.core.config import get_settings
from app.db.session import SessionLocal
from app.seed import seed_demo
from app.services.admin import create_campaign, create_user, get_campaign_by_slug
from app.services.evaluation import evaluate_pending, import_evaluations
from app.services.staff import create_staff


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)

    campaign = sub.add_parser("create-campaign", help="Crea una campaña (cliente)")
    campaign.add_argument("--slug", required=True)
    campaign.add_argument("--name", required=True)
    campaign.add_argument("--color", help="Color principal, ej. #1f6f5c")
    campaign.add_argument(
        "--channels", default="chat,ticket", help="Canales que maneja: chat, ticket o ambos"
    )

    user = sub.add_parser("create-user", help="Crea un analista asignado a una campaña")
    user.add_argument("--username", required=True)
    user.add_argument("--campaign", required=True, help="slug de la campaña")

    evaluate = sub.add_parser("evaluate", help="Evalúa con IA las interacciones pendientes")
    evaluate.add_argument("--campaign", required=True, help="slug de la campaña")
    evaluate.add_argument("--limit", type=int, default=20, help="máximo de interacciones")

    imp = sub.add_parser("import-evaluations", help="Importa evaluaciones hechas fuera de la app")
    imp.add_argument("--campaign", required=True, help="slug de la campaña")
    imp.add_argument("--file", required=True, help="archivo JSON con las evaluaciones")

    base = sub.add_parser(
        "set-baseline", help="Fija los segundos de revisión manual por interacción"
    )
    base.add_argument("--campaign", required=True, help="slug de la campaña")
    base.add_argument("--seconds", type=int, required=True)

    staff = sub.add_parser("create-staff", help="Crea un usuario de staff (developer o manager)")
    staff.add_argument("--username", required=True)
    staff.add_argument("--role", required=True, choices=["developer", "manager"])
    staff.add_argument("--name", default="", help="Nombre para mostrar")

    sub.add_parser("seed-demo", help="Carga campañas y datos sintéticos de ejemplo")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        with SessionLocal() as db:
            if args.command == "create-campaign":
                branding = {"primary_color": args.color} if args.color else {}
                channels = [c.strip() for c in args.channels.split(",") if c.strip()]
                created = create_campaign(db, args.slug, args.name, branding, channels)
                print(f"Campaña creada: {created.slug}")
            elif args.command == "create-user":
                found = get_campaign_by_slug(db, args.campaign)
                if found is None:
                    raise ValueError(f"no existe la campaña '{args.campaign}'")
                password = getpass.getpass(
                    "Contraseña: "
                )  # nunca por argumento (queda en el historial)
                create_user(db, args.username, password, found)
                print(f"Usuario creado: {args.username} -> {found.slug}")
            elif args.command == "evaluate":
                target = get_campaign_by_slug(db, args.campaign)
                if target is None:
                    raise ValueError(f"no existe la campaña '{args.campaign}'")
                provider = get_provider(get_settings())
                run = evaluate_pending(db, target, provider, args.limit)
                print(f"Proveedor: {provider.name}")
                print(
                    f"Evaluadas: {run.evaluated} | Para revisión humana: {run.marked_for_human} "
                    f"| Pospuestas: {run.postponed}" + (f" | Nota: {run.note}" if run.note else "")
                )
            elif args.command == "create-staff":
                password = getpass.getpass("Contraseña: ")
                create_staff(db, args.username, password, args.role, args.name)
                print(f"Staff creado: {args.username} ({args.role})")
            elif args.command == "import-evaluations":
                target = get_campaign_by_slug(db, args.campaign)
                if target is None:
                    raise ValueError(f"no existe la campaña '{args.campaign}'")
                payload = json.loads(Path(args.file).read_text(encoding="utf-8"))
                label = str(payload.get("provider", "import"))
                result = import_evaluations(db, target, payload, label)
                print(f"Importadas: {result.imported} | Ya existían: {result.skipped_existing}")
                for problem in result.errors:
                    print(f"  - {problem}", file=sys.stderr)
                return 1 if result.errors else 0
            elif args.command == "set-baseline":
                target = get_campaign_by_slug(db, args.campaign)
                if target is None:
                    raise ValueError(f"no existe la campaña '{args.campaign}'")
                if args.seconds <= 0:
                    raise ValueError("--seconds debe ser mayor que 0")
                target.settings = {**target.settings, "manual_review_seconds": args.seconds}
                db.commit()
                print(f"Línea base de {target.slug}: {args.seconds} s por interacción")
            else:
                for line in seed_demo(db) or ["nada que crear: los datos demo ya existen"]:
                    print(line)
    except ValueError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
