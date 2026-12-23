"""ERPNext custom DocTypes for the isolated demonstration site only."""
GROUP = "Copilot QIF Group"
READING = "Copilot QIF Reading"
PROCESS = "Copilot Process File"
CASE = "Copilot Demo Case"
STEP = "Copilot Demo Step"
SOURCE = "NIST MTC / QIF"
FILES = "NIST MTC / MTConnect"
DEMO = "SIMULATED"
VERSION = "nist-mtc-v1"
ROLES = ("시연 설계", "시연 구매", "시연 생산", "시연 품질", "시연 영업")

# Source decimals and tolerance strings must never be rounded to ERP currency precision.
GROUP_FIELDS = "source_file inspection_group_id group_key component_ref_ids serial_numbers inspection_status characteristic_count failed_characteristics".split()
READING_FIELDS = "measurement_key characteristic_id characteristic_type characteristic_name target_value minimum maximum defined_as_limit measured_value characteristic_status part needs_check".split()
PROCESS_FIELDS = "source_file part_type machine file_instance_number event_count first_timestamp_in_file last_timestamp_in_file event_types sha256 inspection_join_state".split()
INTEGER = {"characteristic_count","failed_characteristics","file_instance_number","event_count","row_id"}
NUMERIC = INTEGER | {"needs_check"}


def field(key, kind=None, options=None, visible=False):
    if not kind:
        kind = "Int" if key in INTEGER else "Check" if key=="needs_check" else "Small Text" if key=="event_types" else "Data"
    return dict(fieldname=key, label=key.replace("_"," ").title(), fieldtype=kind,
                options=options, in_list_view=int(visible))


def schema():
    def source(fields, show):
        return [field(k,visible=k in show) for k in fields]
    def head():
        return [field("record_code",visible=True), field("origin",visible=True), field("dataset_id")]
    def ref():
        return [field("reference_item","Link","Item"), field("relation_note","Small Text")]
    return {
        READING: [field("row_id"), *source(READING_FIELDS, ("characteristic_name","measured_value","characteristic_status"))],
        STEP: [field("stage_name",visible=True), field("doc_no",visible=True),field("doc_label",visible=True),
               field("step_state",visible=True), field("event_day","Date"), field("part_family"),
               field("step_title"), field("step_note","Small Text"), field("links_json","Long Text"), field("origin")],
        GROUP: [*head(),field("row_id"), *source(GROUP_FIELDS, ("inspection_group_id","inspection_status")),
                *ref(),field("readings","Table",READING)],
        PROCESS: [*head(),field("row_id"),*source(PROCESS_FIELDS, ("part_type","machine")), *ref()],
        CASE: [*head(),field("finished_item","Link","Item",True), field("product_title"),field("customer_title"),
               field("serial_code"), field("ecn_no"),field("ecr_no"),field("steps","Table",STEP),
               field("route_json","Long Text")],
    }
