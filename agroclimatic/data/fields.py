"""
Describes each record type's fields (label, kind, limits, choices) from the pydantic schema, so
spreadsheet import and record editing work for every collection without hand-written forms.
"""

from __future__ import annotations

import types
import typing
from dataclasses import dataclass, field

from pydantic import AfterValidator

from .schema import SCHEMAS, _check_date

# Human-readable column headings with units. Field names not listed fall back to their own name.
LABELS: dict[str, str] = {
    "botanicalName": "Botanical name",
    "commonName": "Common name",
    "family": "Family",
    "storageBehaviour": "Seed storage behaviour",
    "notes": "Notes",
    "lotNumber": "Lot number",
    "speciesId": "Species",
    "seedLotId": "Seed lot",
    "batchId": "Batch",
    "collectionDate": "Collection date",
    "stockKg": "Stock (kg)",
    "moistureContentPct": "Moisture content (%)",
    "viabilityPct": "Viability (%)",
    "thousandSeedWeightG": "1000-seed weight (g)",
    "batchNumber": "Batch number",
    "sowingDate": "Sowing date",
    "seedsSown": "Seeds sown",
    "bedTrayNumber": "Bed / tray",
    "substrateMix": "Substrate mix",
    "areaSownM2": "Area sown (m²)",
    "status": "Stage",
    "date": "Date",
    "count": "Count",
    "sampleSize": "Sample size (n)",
    "avgHeightCm": "Height (cm)",
    "avgRCDmm": "Root-collar diameter (mm)",
    "avgLeaves": "Leaves (count)",
    "leafAreaIndex": "Leaf area index",
    "spadValue": "SPAD",
    "shootFreshWeight": "Shoot fresh mass (g)",
    "rootFreshWeight": "Root fresh mass (g)",
    "shootDryWeight": "Shoot dry mass (g)",
    "rootDryWeight": "Root dry mass (g)",
    "plant": "Plant tag",
    "heightCm": "Height (cm)",
    "rcdMm": "Root-collar diameter (mm)",
    "vpdMean": "VPD, mean of readings (kPa)",
    "readings": "Logged readings",
    "coverage": "Day covered (%)",
    "tempMin": "T min (°C)",
    "tempMax": "T max (°C)",
    "tempMean": "T mean (°C)",
    "humidity": "Relative humidity (%)",
    "lightIntensity": "PAR (µmol m⁻² s⁻¹)",
    "photoperiod": "Photoperiod (h)",
    "co2": "CO₂ (ppm)",
    "npkRatio": "N-P-K ratio",
    "dosage": "Dose (mg L⁻¹)",
    "ph": "pH",
    "ec": "EC (mS cm⁻¹)",
    "pestDiseaseName": "Pest or disease",
    "incidencePercentage": "Incidence (%)",
    "severityScale": "Severity (1–5)",
    "treatmentChemical": "Treatment applied",
    "treatmentType": "Treatment type",
    "duration": "Duration",
    "concentration": "Concentration",
    "causeCode": "Cause",
    "daysToDeath": "Days to death",
    "method": "Method",
    "volumeL": "Volume (L)",
    "durationMin": "Duration (min)",
    "phIn": "pH in",
    "phOut": "pH out",
    "ecIn": "EC in (mS cm⁻¹)",
    "ecOut": "EC out (mS cm⁻¹)",
    "volumeMl": "Leachate volume (mL)",
    "appliedMl": "Volume applied (mL)",
    "collectorName": "Collector",
    "lat": "Latitude (°)",
    "lng": "Longitude (°)",
    "elevation": "Elevation (m)",
    "aspect": "Aspect",
    "climateZone": "Climate zone",
    "canopyPosition": "Canopy position",
    "motherTreeCount": "Mother trees",
    "genotypeMarkers": "Genotype markers",
    "phenotypeTraits": "Phenotype traits",
    "instrumentName": "Instrument",
    "instrumentType": "Instrument type",
    "calibrationDate": "Calibrated on",
    "nextDueDate": "Next due",
    "standardUsed": "Reference standard",
    "calibratedBy": "Calibrated by",
}

# Common abbreviations accepted as spreadsheet headings (units in brackets are ignored when matching).
ALIASES: dict[str, tuple[str, ...]] = {
    "humidity": ("RH", "Rel humidity", "Humidity"),
    "lightIntensity": ("PAR", "Light", "PPFD"),
    "photoperiod": ("Day length",),
    "tempMin": ("Tmin", "Min temp", "Minimum temperature"),
    "tempMax": ("Tmax", "Max temp", "Maximum temperature"),
    "tempMean": ("Tmean", "Mean temp", "Mean temperature"),
    "co2": ("CO2",),
    "avgHeightCm": ("Height", "Mean height"),
    "avgRCDmm": ("RCD", "Collar diameter", "Root collar diameter"),
    "plant": ("Plant", "Tag", "Plant ID", "Seedling"),
    "heightCm": ("Height",),
    "rcdMm": ("RCD", "Collar diameter", "Root collar diameter"),
    "seedsSown": ("Seeds",),
    "dosage": ("Dose",),
    "incidencePercentage": ("Incidence",),
    "severityScale": ("Severity",),
    "lat": ("Lat", "Latitude"),
    "lng": ("Lon", "Long", "Longitude"),
    "elevation": ("Altitude", "Elev"),
    "sampleSize": ("n", "Sample size"),
    "batchId": ("Batch number", "Batch no"),
    "speciesId": ("Botanical name", "Species name"),
    "seedLotId": ("Lot", "Lot number", "Seed lot number"),
}

# Collections whose records are flat enough to import from a sheet and edit in a form.
TABULAR = (
    "species",
    "seedLots",
    "batches",
    "germinationCounts",
    "growthMeasurements",
    "plantMeasurements",
    "climateReadings",
    "fertigationEvents",
    "pestObservations",
    "preSowingTreatments",
    "mortalityEvents",
    "irrigationEvents",
    "leachateTests",
    "provenanceRecords",
    "calibrations",
)

COLLECTION_LABELS: dict[str, str] = {
    "species": "Species",
    "seedLots": "Seed lots",
    "batches": "Nursery batches",
    "germinationCounts": "Germination counts",
    "growthMeasurements": "Growth measurements",
    "plantMeasurements": "Individual plant measurements",
    "climateReadings": "Climate readings",
    "fertigationEvents": "Fertigation events",
    "pestObservations": "Pest & disease observations",
    "preSowingTreatments": "Pre-sowing treatments",
    "mortalityEvents": "Mortality events",
    "irrigationEvents": "Irrigation events",
    "leachateTests": "Leachate tests",
    "provenanceRecords": "Provenance records",
    "calibrations": "Calibrations",
}

_SYSTEM = {"id", "createdAt", "updatedAt", "isExample", "needsReview", "legacyBatchLabel", "greenhouseId"}
_REFS = {"batchId": "batch", "speciesId": "species", "seedLotId": "seedLot"}


@dataclass
class FieldSpec:
    name: str
    label: str
    kind: str
    """text, int, float, date, choice, bool, batch, species or seedLot"""
    required: bool
    nullable: bool = False
    """The field may be left empty (stored as no value); other optional text fields store ""."""
    choices: tuple = ()
    lo: float | None = None
    hi: float | None = None
    metadata: list = field(default_factory=list, repr=False)


def _unwrap(annotation) -> tuple[object, list, bool]:
    """(base type, metadata, optional) for Optional[Annotated[T, ...]] and friends."""
    meta: list = []
    optional = False
    while True:
        origin = typing.get_origin(annotation)
        if origin is typing.Annotated:
            base, *extra = typing.get_args(annotation)
            for m in extra:  # Field(ge=…) arrives as a FieldInfo holding Ge/Le objects
                meta.extend(getattr(m, "metadata", None) or [m])
            annotation = base
        elif origin in (typing.Union, types.UnionType):
            args = [a for a in typing.get_args(annotation) if a is not type(None)]
            optional = optional or len(args) < len(typing.get_args(annotation))
            if len(args) != 1:
                return annotation, meta, optional
            annotation = args[0]
        else:
            return annotation, meta, optional


def fields_of(collection: str) -> list[FieldSpec]:
    """Editable fields of a collection, in schema order (lists and nested objects are left out)."""
    out = []
    for name, info in SCHEMAS[collection].model_fields.items():
        if name in _SYSTEM:
            continue
        base, meta, optional = _unwrap(info.annotation)
        meta = list(info.metadata) + meta
        if name in _REFS:
            kind = _REFS[name]
        elif any(isinstance(m, AfterValidator) and m.func is _check_date for m in meta):
            kind = "date"
        elif typing.get_origin(base) is typing.Literal:
            kind = "choice"
        elif base is bool:
            kind = "bool"
        elif base is int:
            kind = "int"
        elif base is float:
            kind = "float"
        elif base is str:
            kind = "text"
        else:
            continue  # lists, dicts, nested records
        lo = next((getattr(m, "ge", None) for m in meta if getattr(m, "ge", None) is not None), None)
        hi = next((getattr(m, "le", None) for m in meta if getattr(m, "le", None) is not None), None)
        out.append(
            FieldSpec(
                name=name,
                label=LABELS.get(name, name),
                kind=kind,
                required=info.is_required() and not optional,
                nullable=optional,
                choices=typing.get_args(base) if kind == "choice" else (),
                lo=lo,
                hi=hi,
                metadata=meta,
            )
        )
    return out
