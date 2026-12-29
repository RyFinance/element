"""The same strict experiment contract for HTTP, disk, worker and CLI."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Settings(Model):
    calculator: Literal["chgnet", "emt", "tersoff"] = "chgnet"
    device: Literal["cpu", "mps"] = "cpu"
    steps: int = Field(80, ge=1, le=1000)
    fmax: float = Field(0.03, gt=0, le=0.25)
    stress_tol: float = Field(0.2, gt=0, le=2)
    variable_cell: bool = True
    optimizer: Literal["BFGS", "FIRE"] = "BFGS"
    fixed: list[Annotated[int, Field(ge=0, lt=64)]] = []
    eos: bool = True
    elastic: bool = False
    relax_ions: bool = True
    volume_span: float = Field(0.05, ge=0.01, le=0.1)
    volume_points: Literal[7, 9, 11, 13, 15, 17, 19, 21, 23, 25, 27, 29, 31] = 9

    @model_validator(mode="after")
    def checks(self):
        if self.calculator != "chgnet" and self.device != "cpu":
            raise ValueError("Classical potentials run on CPU")
        if len(self.fixed) != len(set(self.fixed)):
            raise ValueError("Repeated constraint")
        return self


class Campaign(Model):
    name: str = Field("Lightweight ceramics", min_length=1, max_length=120)
    question: str = Field(
        "Which small ordered cells combine low density and high incompressibility?", max_length=1000
    )
    hypothesis: str = Field(
        "Network and ionic solids can meet both density and bulk modulus bounds.", max_length=1000
    )
    elements: list[Literal["Mg", "Al", "Si", "O", "B", "C", "N"]] = Field(
        default=["Al", "Mg", "Si", "O"], min_length=1
    )
    exclude: list[str] = []
    prototypes: list[str] = []
    material_ids: list[str] = []
    policy: Literal["adaptive", "random", "enumerate", "evolution"] = "adaptive"
    seed: int = Field(42, ge=0, le=2**32 - 1)
    budget: int = Field(6, ge=1, le=100)
    max_atoms: int = Field(12, ge=1, le=64)
    minutes: float = Field(30, gt=0, le=10080)
    memory_gb: float = Field(6, ge=0.25, le=64)
    priority: int = Field(0, ge=-100, le=100)
    density_max: float = Field(3.7, gt=0, le=20)
    bulk_min: float = Field(85, ge=0, le=1000)
    density_weight: float = Field(0.45, ge=0, le=1)
    uncertainty_penalty: float = Field(0.5, ge=0, le=10)
    verify: bool = True
    stop_after_hits: int | None = Field(None, ge=1)
    settings: Settings = Settings()
    stage: Literal["exploratory", "confirmatory"] = "exploratory"
    learn_from: str | None = None
    reuse_cache: bool = True

    @model_validator(mode="after")
    def checks(self):
        if self.stage == "confirmatory" and self.learn_from:
            raise ValueError("Confirmatory comparisons must start cold")
        if self.material_ids and self.prototypes:
            raise ValueError("Choose imported inputs or prototypes")
        if len(self.elements) != len(set(self.elements)) or not set(self.elements) & {
            "Mg",
            "Al",
            "Si",
            "B",
        }:
            raise ValueError("Choose distinct permitted elements including a metal, B or Si")
        if self.settings.fixed and not self.material_ids:
            raise ValueError("Atom indices require explicit material inputs")
        return self
