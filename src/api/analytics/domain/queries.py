from pydantic import ConfigDict, Field

from src.api.analytics.domain.references import Indicator, ReferenceCode
from src.api.analytics.domain.series import MeasurementKind, SeriesPoint
from src.core.schema import BaseModel, PageQuery


class SeriesQuery(PageQuery):
    model_config = ConfigDict(extra="forbid")

    kind: MeasurementKind


class GrowthQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    indicator: Indicator
    include_reference_bands: bool = False
    reference_code: ReferenceCode | None = None


class SeriesPointResponse(SeriesPoint):
    pass


class SeriesResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    patient_id: str
    measurement_kind: MeasurementKind
    points: list[SeriesPointResponse]
    total: int = Field(ge=0)
