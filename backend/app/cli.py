"""Comandos de administración. Uso: python -m app.cli <comando> --help"""

import argparse
import getpass
import json
import sys
from datetime import date
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.providers import get_provider
from app.core.config import get_settings
from app.db.models import Campaign
from app.db.session import SessionLocal
from app.ingest.csv_source import FileError, parse_csv
from app.ingest.service import ingest
from app.jobs.nightly import evaluate_campaign
from app.jobs.scheduler import run_forever
from app.reports.data import yesterday
from app.reports.mailer import EmailError, SmtpSender
from app.reports.service import ReportError, send_report, set_recipients
from app.seed import seed_demo
from app.services.admin import create_campaign, create_user, get_campaign_by_slug
from app.services.evaluation import evaluate_pending, import_evaluations
from app.services.staff import create_staff


def _campaign(db: Session, slug: str) -> Campaign:
    found = get_campaign_by_slug(db, slug)
    if found is None:
        raise ValueError(f"no existe la campaña '{slug}'")
    return found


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

    ingest_cmd = sub.add_parser(
        "import-interactions", help="Carga chats/tickets desde un CSV (anonimiza antes de guardar)"
    )
    ingest_cmd.add_argument("--campaign", required=True, help="slug de la campaña")
    ingest_cmd.add_argument("--file", required=True, help="CSV (formato: data/imports/README.md)")
    ingest_cmd.add_argument(
        "--dry-run", action="store_true", help="solo revisa el archivo, no guarda nada"
    )

    base = sub.add_parser(
        "set-baseline", help="Fija los segundos de revisión manual por interacción"
    )
    base.add_argument("--campaign", required=True, help="slug de la campaña")
    base.add_argument("--seconds", type=int, required=True)

    staff = sub.add_parser("create-staff", help="Crea un usuario de staff (developer o manager)")
    staff.add_argument("--username", required=True)
    staff.add_argument("--role", required=True, choices=["developer", "manager"])
    staff.add_argument("--name", default="", help="Nombre para mostrar")

    recips = sub.add_parser(
        "set-report-recipients", help="Define quién recibe el reporte diario de una campaña"
    )
    recips.add_argument("--campaign", required=True, help="slug de la campaña")
    recips.add_argument("--emails", required=True, help="correos separados por coma")

    report = sub.add_parser("send-report", help="Envía ya el reporte diario de una campaña")
    report.add_argument("--campaign", required=True, help="slug de la campaña")
    report.add_argument("--date", help="día del reporte AAAA-MM-DD (por defecto, ayer)")

    sub.add_parser(
        "scheduler",
        help="Proceso de tareas programadas: evaluación nocturna y reporte diario",
    )
    sub.add_parser("report-scheduler", help="Alias de 'scheduler' (nombre anterior)")
    sub.add_parser(
        "run-nightly", help="Corre ya la evaluación nocturna de todas las campañas activas"
    )
    sub.add_parser("seed-demo", help="Carga campañas y datos sintéticos de ejemplo")
    return parser


def _import_interactions(db: Session, slug: str, path: Path, dry_run: bool) -> int:
    target = _campaign(db, slug)
    if target.status != "active":
        raise ValueError(f"la campaña '{slug}' no está activa")
    raw = path.read_bytes()
    result = ingest(
        db,
        target,
        parse_csv(raw),
        created_by="cli",
        timezone=get_settings().report_timezone,
        filename=path.name,
        raw=raw,
        dry_run=dry_run,
    )
    verb = "Se importarían" if dry_run else "Importadas"
    print(
        f"{verb}: {result.imported} de {result.rows} | Ya existían: {result.skipped_existing} "
        f"| Con error: {result.errors} | Agentes nuevos: {len(result.new_agents)}"
    )
    if result.redactions:
        hidden = ", ".join(f"{label} {count}" for label, count in sorted(result.redactions.items()))
        print(f"Datos personales ocultados: {hidden}")
    for problem in result.error_messages:
        print(f"  - {problem}", file=sys.stderr)
    return 1 if result.errors else 0


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.command in ("scheduler", "report-scheduler"):
        run_forever()
        return 0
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
            elif args.command == "run-nightly":
                settings = get_settings()
                summary = {}
                for target in db.scalars(select(Campaign).where(Campaign.status == "active")):
                    summary[target.slug] = evaluate_campaign(
                        db, target, get_provider(settings), settings
                    )
                for slug, totals in summary.items():
                    print(
                        f"{slug}: evaluadas {totals.evaluated} | revisión humana "
                        f"{totals.marked_for_human} | pospuestas {totals.postponed}"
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
            elif args.command == "import-interactions":
                return _import_interactions(db, args.campaign, Path(args.file), args.dry_run)
            elif args.command == "set-baseline":
                target = get_campaign_by_slug(db, args.campaign)
                if target is None:
                    raise ValueError(f"no existe la campaña '{args.campaign}'")
                if args.seconds <= 0:
                    raise ValueError("--seconds debe ser mayor que 0")
                target.settings = {**target.settings, "manual_review_seconds": args.seconds}
                db.commit()
                print(f"Línea base de {target.slug}: {args.seconds} s por interacción")
            elif args.command == "set-report-recipients":
                target = _campaign(db, args.campaign)
                saved = set_recipients(
                    db,
                    target,
                    args.emails.split(","),
                    get_settings().report_domain_list,
                    changed_by="cli",
                )
                print(f"Destinatarios de {target.slug}: {', '.join(saved) or '(ninguno)'}")
            elif args.command == "send-report":
                target = _campaign(db, args.campaign)
                settings = get_settings()
                day = (
                    date.fromisoformat(args.date)
                    if args.date
                    else yesterday(settings.report_timezone)
                )
                sent = send_report(db, target, day, SmtpSender(settings), settings)
                if sent.status != "sent":
                    raise ValueError(sent.error or "no se pudo enviar")
                print(f"Reporte de {day} enviado a: {', '.join(sent.recipients)}")
            else:
                for line in seed_demo(db) or ["nada que crear: los datos demo ya existen"]:
                    print(line)
    except FileError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except ReportError as error:
        print(f"Error: {error.message}", file=sys.stderr)
        return 1
    except EmailError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except ValueError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
