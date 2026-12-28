from app.models.schemas import StructuredTheorem


class Retriever:
    def retrieve(
        self,
        theorem_text: str,
        structured: StructuredTheorem | None,
        k: int,
    ) -> list[str]:
        del theorem_text, structured, k
        return []
