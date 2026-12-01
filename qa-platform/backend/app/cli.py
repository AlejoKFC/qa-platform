"""Comandos de administración. Uso: python -m app.cli <comando> --help"""

import argparse
import getpass
import sys

from app.ai.providers import get_provider
from app.core.config import get_settings
from app.db.session import SessionLocal
from app.seed import seed_demo
from app.services.admin import create_campaign, create_user, get_campaign_by_slug
from app.services.evaluation import evaluate_pending


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)

    campaign = sub.add_parser("create-campaign", help="Crea una campaña (cliente)")
    campaign.add_argument("--slug", required=True)
    campaign.add_argument("--name", required=True)
    campaign.add_argument("--color", help="Color principal, ej. #1f6f5c")

    user = sub.add_parser("create-user", help="Crea un analista asignado a una campaña")
    user.add_argument("--username", required=True)
    user.add_argument("--campaign", required=True, help="slug de la campaña")

    evaluate = sub.add_parser("evaluate", help="Evalúa con IA las interacciones pendientes")
    evaluate.add_argument("--campaign", required=True, help="slug de la campaña")
    evaluate.add_argument("--limit", type=int, default=20, help="máximo de interacciones")

    sub.add_parser("seed-demo", help="Carga campañas y datos sintéticos de ejemplo")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        with SessionLocal() as db:
            if args.command == "create-campaign":
                branding = {"primary_color": args.color} if args.color else {}
                created = create_campaign(db, args.slug, args.name, branding)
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
            else:
                for line in seed_demo(db) or ["nada que crear: los datos demo ya existen"]:
                    print(line)
    except ValueError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
