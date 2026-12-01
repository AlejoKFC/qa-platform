from sqlalchemy import Select, select

from app.db.models import Evaluation, Interaction, Rubric


def scoped_select[M: (Interaction, Rubric, Evaluation)](
    model: type[M], campaign_id: int
) -> Select[M]:
    """Único punto por donde se consultan datos de una campaña.

    Toda ruta que lea Interaction, Rubric o Evaluation debe pasar por aquí;
    así el aislamiento entre clientes no depende de que cada endpoint se acuerde del filtro.
    """
    return select(model).where(model.campaign_id == campaign_id)
