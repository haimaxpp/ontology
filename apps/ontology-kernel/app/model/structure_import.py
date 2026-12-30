"""Parse portable structure JSON; never accept client-supplied change operations."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StringConstraints

from app.model.draft_changes import GovernanceProblem

MAX_DEFINITIONS = 500
MAX_STRUCTURE_BYTES = 512 * 1024
LocalName = Annotated[str, StringConstraints(pattern=r"^[A-Za-z][A-Za-z0-9_-]*$", max_length=128)]
PackageKey = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,31}$")]
ObjectRef = Annotated[str, StringConstraints(
    pattern=r"^(?:[a-z][a-z0-9_]{0,31}:)?[A-Za-z][A-Za-z0-9_-]*$", max_length=161,
)]
TargetRef = Annotated[str, StringConstraints(
    pattern=r"^(?:[a-z][a-z0-9_]{0,31}:)?[A-Za-z][A-Za-z0-9_-]*(?:\.[A-Za-z][A-Za-z0-9_-]*)?$",
    max_length=290,
)]
Label = Annotated[str, StringConstraints(pattern=r"^[^\x00]*$", max_length=512)]
NamedImplementation = Annotated[str, StringConstraints(pattern=r"^[A-Za-z][A-Za-z0-9_.-]*$", max_length=160)]
References = Annotated[list[ObjectRef], Field(max_length=MAX_DEFINITIONS)]


class StructureModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class Definition(StructureModel):
    localName: LocalName
    label: Label | None = None


class ObjectDefinition(Definition):
    primaryKey: LocalName = "id"
    colorToken: Label | None = None
    definition: Annotated[str, StringConstraints(max_length=8000)] | None = None
    interfaces: References = Field(default_factory=list)


class PropertyDefinition(Definition):
    ownerLocalName: LocalName
    dataType: Literal["string", "integer", "decimal", "boolean", "date", "dateTime", "enum"]
    required: bool = False
    enumValues: list[Label] | None = None


class LinkDefinition(Definition):
    sourceRef: ObjectRef
    targetRef: ObjectRef
    cardinality: Literal["1:1", "1:N", "N:1", "N:M"]
    directed: bool = True
    temporal: bool = False
    inverseRef: ObjectRef | None = None


class InterfaceDefinition(Definition):
    requiredProps: list[LocalName] = Field(default_factory=list, max_length=MAX_DEFINITIONS)
    requiredLinks: References = Field(default_factory=list)
    builtin: bool = False


class ConstraintDefinition(Definition):
    targetKind: Literal["object_type", "property", "link_type"]
    targetRef: TargetRef
    constraintKind: Literal["shacl_shape", "axiom", "note"]
    payload: dict[str, JsonValue] = Field(default_factory=dict)


class CapabilityDefinition(Definition):
    adapter: NamedImplementation | None = None
    paramSchema: dict[str, JsonValue] = Field(default_factory=lambda: {"type": "object"})
    resultSchema: dict[str, JsonValue] = Field(default_factory=lambda: {"type": "object"})
    roles: list[Label] = Field(default_factory=list, max_length=MAX_DEFINITIONS)
    bindTypeRefs: References = Field(default_factory=list)


class FunctionDefinition(CapabilityDefinition):
    sideEffect: Literal[False]
    timeoutMs: int = Field(default=5000, gt=0, le=2**31 - 1)


class ActionDefinition(CapabilityDefinition):
    risk: Literal["L1", "L2", "L3"]
    ruleRefs: References = Field(default_factory=list)


class RuleDefinition(Definition):
    evaluator: NamedImplementation
    inputMap: dict[str, JsonValue] = Field(default_factory=dict)
    reasonCode: Label | None = None
    evidenceFields: list[Label] = Field(default_factory=list, max_length=MAX_DEFINITIONS)


class StructureDocument(StructureModel):
    schemaVersion: Literal[1]
    packageKey: PackageKey
    releaseSetId: str | None = None
    imports: list[PackageKey] = Field(default_factory=list, max_length=MAX_DEFINITIONS)
    objectTypes: list[ObjectDefinition] = Field(default_factory=list, max_length=MAX_DEFINITIONS)
    properties: list[PropertyDefinition] = Field(default_factory=list, max_length=MAX_DEFINITIONS)
    linkTypes: list[LinkDefinition] = Field(default_factory=list, max_length=MAX_DEFINITIONS)
    interfaces: list[InterfaceDefinition] = Field(default_factory=list, max_length=MAX_DEFINITIONS)
    constraints: list[ConstraintDefinition] = Field(default_factory=list, max_length=MAX_DEFINITIONS)
    functions: list[FunctionDefinition] = Field(default_factory=list, max_length=MAX_DEFINITIONS)
    actions: list[ActionDefinition] = Field(default_factory=list, max_length=MAX_DEFINITIONS)
    businessRules: list[RuleDefinition] = Field(default_factory=list, max_length=MAX_DEFINITIONS)

    def operations(self) -> list[dict]:
        objects, properties = _normalise_primary_keys(self.objectTypes, self.properties)
        groups = (
            ("create_interface", self.interfaces),
            ("create_object_type", objects),
            ("create_property", properties),
            ("create_link_type", self.linkTypes),
            ("create_constraint", self.constraints),
            ("create_business_rule", self.businessRules),
            ("create_function", self.functions),
            ("create_action", self.actions),
        )
        return [{"kind": kind, **(item if isinstance(item, dict) else item.model_dump(exclude_none=True))}
                for kind, items in groups for item in items]


def _normalise_primary_keys(
    objects: list[ObjectDefinition], properties: list[PropertyDefinition],
) -> tuple[list[dict], list[PropertyDefinition]]:
    keys = {(obj.localName, obj.primaryKey) for obj in objects}
    explicit = [prop for prop in properties if (prop.ownerLocalName, prop.localName) in keys]
    labels = {(prop.ownerLocalName, prop.localName): prop.label for prop in explicit}
    if len(labels) != len(explicit) or any(
        prop.dataType != "string" or not prop.required or prop.enumValues for prop in explicit
    ):
        raise GovernanceProblem("validation_error", "主键只能声明一次，且必须为必填字符串")
    return ([
        {**obj.model_dump(exclude_none=True), "primaryKeyLabel": labels.get((obj.localName, obj.primaryKey))}
        for obj in objects
    ], [prop for prop in properties if (prop.ownerLocalName, prop.localName) not in keys])


class StructureBundle(StructureModel):
    schemaVersion: Literal[1]
    releaseSetId: str | None = None
    packages: list[dict[str, JsonValue]] = Field(min_length=1, max_length=MAX_DEFINITIONS)
