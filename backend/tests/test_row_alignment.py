from app.pipeline.reconcile import align
from app.schemas.extraction import ExtractedField, LineItem


def _item(name: str) -> LineItem:
    li = LineItem(id=name, index=0)
    li.name = ExtractedField(kind="text", value=name)
    return li


def test_layout_rows_with_quantity_prefix_merge_with_vision_rows():
    vision = [_item("Chocolate Nutty Dates Pudding"), _item("Tender Coconut Water"), _item("Lasooni Methi Chicken, Bhindi Chana & Jeera Pulao")]
    layout = [_item("1 x Chocolate Nutty Dates Pudding"), _item("1 x Tender Coconut Water"), _item("1 x Lasooni Methi Chicken, Bhindi Chana & Jeera Pulao")]
    assert align(vision, layout) == [(0, 0), (1, 1), (2, 2)]


def test_different_items_do_not_merge():
    assert align([_item("Tender Coconut Water")], [_item("Item(s) Total")]) == [(0, None), (None, 0)]


def test_layout_text_fragments_without_amounts_are_dropped_when_vision_has_rows():
    from app.pipeline.reconcile import merge_results
    from app.schemas.extraction import ExtractionResult

    def priced(name: str) -> LineItem:
        li = _item(name)
        li.amount = ExtractedField(kind="money", value="9700.00")
        return li

    v, r = ExtractionResult(), ExtractionResult()
    v.line_items = [priced("Himalaya Herbal Cream"), priced("Himalaya Herbal Cream")]
    r.line_items = [_item("1. Himalaya Herbal Cream"), _item("Neem Edition"), _item("2. Himalaya Herbal Cream"), _item("Neem Edition")]
    out = merge_results(v, r, [], None, None)
    assert len(out.line_items) == 2
