import importlib.util
from docx.oxml.ns import qn
from itertools import groupby
from docx.text.run import Run
from docx import Document
from io import BytesIO
import threading
from typing import Dict
from django.conf import settings

_lock = threading.Lock()
_registry: Dict[str, "DocTranslator"] = {}

class DocTranslator:
    PLACEHOLDERS = {
        "\t": "XZY0",
        "\u00A0": "XZY1",  # non-breaking space
        "\u00AD": "",            # soft hyphen (çoğu zaman görünmez, sorun çıkarır)
    }

    REVERSE_PLACEHOLDERS = {v: k for k, v in PLACEHOLDERS.items() if v}

    def __init__(self, translate_type=None):
        if importlib.util.find_spec("transformers") is None:
            raise ImportError(
                "NLP translation dependencies are not installed because "
                "their PyTorch dependency is currently blocked by CVE-2025-3000. "
                "Install a non-vulnerable PyTorch-backed NLP stack before using "
                "this Word translation feature."
            )

        from transformers import MarianMTModel, MarianTokenizer

        model_id = get_translation_model_path(translate_type)
        if not model_id:
            raise ValueError("Unsupported translate type.")

        self.tokenizer = MarianTokenizer.from_pretrained(model_id, local_files_only=True)
        self.model = MarianMTModel.from_pretrained(model_id, local_files_only=True)

    def translate_text(self, text: str) -> str:
        text = text.strip()
        if not text:
            return text

        # Tokenize once so even a single long technical identifier reaches the model in full.
        ids = self.tokenizer.encode(text, add_special_tokens=False, truncation=False, verbose=False)
        model_limit = min(512, self.tokenizer.model_max_length, self.model.config.max_position_embeddings)
        budget = model_limit - self.tokenizer.num_special_tokens_to_add(pair=False)
        if budget <= 0:
            raise ValueError("The translation model has no input token capacity.")
        translated_parts = []
        for start in range(0, len(ids), budget):
            tokens = self.tokenizer.prepare_for_model(
                ids[start:start + budget], add_special_tokens=True, return_tensors="pt",
                return_token_type_ids=False, truncation=False, prepend_batch_axis=True,
            )
            translated = self.model.generate(**tokens)
            translated_parts.append(self.tokenizer.decode(translated[0], skip_special_tokens=True))
        return " ".join(translated_parts)

    def protect_specials(self, s: str) -> str:
        for k, v in self.PLACEHOLDERS.items():
            s = s.replace(k, v)
        return s

    def restore_specials(self, s: str) -> str:
        # soft hyphen'i geri koymuyoruz (bilerek)
        for k, v in self.REVERSE_PLACEHOLDERS.items():
            s = s.replace(k, v)
        return s

    @staticmethod
    def field_runs(root):
        """Collect complex field runs, including results spanning multiple paragraphs."""
        protected = set()
        depth = 0
        run_tag, field_tag, type_attr = map(qn, ("w:r", "w:fldChar", "w:fldCharType"))
        for run in root.iter(run_tag):
            if depth:
                protected.add(run)
            for field in run.iter(field_tag):
                protected.add(run)
                marker = field.get(type_attr)
                if marker == "begin":
                    depth += 1
                elif marker == "end":
                    depth = max(0, depth - 1)
        return protected

    def redistribute_by_original_lengths(self, translated: str, run_lengths: list[int]) -> list[str]:
        """
        Çevrilen metni, orijinal run uzunluk oranlarına göre bölüp geri dağıtır.
        - Kelime parçalamayı azaltmak için önce hedef aralıkta en yakın boşluğu arar.
        - Eğer hiç boşluk yoksa sert keser.
        """
        total = sum(run_lengths)
        if total <= 0:
            return [translated] + [""] * (len(run_lengths) - 1)

        # Hedef kesim noktaları (kümülatif)
        cut_targets = []
        acc = 0
        for L in run_lengths[:-1]:
            acc += L
            cut_targets.append(acc / total)

        # Çevrilen metin üzerinde kesimler
        N = len(translated)
        cuts = []
        last = 0

        for ratio in cut_targets:
            target_idx = int(round(ratio * N))

            # hedefin çevresinde boşluk arayalım
            best = None
            window = 25  # ne kadar yakın arayalım
            lo = max(last, target_idx - window)
            hi = min(N, target_idx + window)

            # sağa doğru boşluk bulma öncelikli (kelimeyi bölmemek için)
            for i in range(target_idx, hi):
                if translated[i:i+1].isspace():
                    best = i + 1
                    break
            if best is None:
                # sola doğru bak
                for i in range(target_idx, lo, -1):
                    if translated[i-1:i].isspace():
                        best = i
                        break

            if best is None:
                best = target_idx

            cuts.append(best)

        parts = []
        prev = 0
        for c in cuts:
            parts.append(translated[prev:c])
            prev = c
        parts.append(translated[prev:])

        # Parça sayısı run sayısı ile aynı olmalı
        if len(parts) < len(run_lengths):
            parts += [""] * (len(run_lengths) - len(parts))
        elif len(parts) > len(run_lengths):
            # Fazlalığı sona birleştir
            extra = "".join(parts[len(run_lengths)-1:])
            parts = parts[:len(run_lengths)-1] + [extra]

        return parts

    def translate_paragraph_preserve_runs(self, paragraph, protected):
        # Work with contiguous editable runs. A simple field, drawing, hyperlink or
        # bookmark is a boundary, so assigning Run.text cannot erase that structure.
        run_tag = qn("w:r")
        text_tags = {qn(tag) for tag in ("w:rPr", "w:t", "w:tab", "w:br", "w:cr")}

        def editable(element):
            return (element.tag == run_tag and element not in protected
                    and all(child.tag in text_tags for child in element))

        for is_editable, group in groupby(paragraph._p, key=editable):
            if is_editable:
                self.translate_runs([Run(element, paragraph) for element in group])

    def translate_runs(self, runs):
        texts = [run.text for run in runs]
        joined_raw = "".join(texts)
        if not joined_raw.strip():
            return
        # Koruma: tab, nbsp vb.
        protected = self.protect_specials(joined_raw)

        # Çevir
        translated = self.translate_text(protected)
        translated = self.restore_specials(translated)
        # Preserve whitespace separating inline fields, bookmarks and other run groups.
        leading = joined_raw[:len(joined_raw) - len(joined_raw.lstrip())]
        trailing = joined_raw[len(joined_raw.rstrip()):]
        translated = leading + translated.strip() + trailing

        # Run uzunlukları (sadece text uzunluğu; boş run’lar da dahil olsun ki stil yapısı korunabilsin)
        run_lengths = [len(t) for t in texts]
        if sum(run_lengths) == 0:
            # hepsi boşsa
            return

        parts = self.redistribute_by_original_lengths(translated, run_lengths)

        # Yaz
        for r, new_text in zip(runs, parts):
            r.text = new_text

    def translate_document_paragraphs(self, doc):
        paragraphs = list(self.iter_all_paragraphs(doc))
        protected_by_part = {}
        for index, (paragraph, _, _, kind) in enumerate(paragraphs, start=1):
            root = paragraph.part.element
            if root not in protected_by_part:
                protected_by_part[root] = self.field_runs(root)
            self.translate_paragraph_preserve_runs(paragraph, protected_by_part[root])
            yield index, len(paragraphs), kind

    def iter_all_paragraphs(self, doc: Document):
        # Ana gövde paragrafları
        total_paragraphs = len(doc.paragraphs)
        for i, p in enumerate(doc.paragraphs):
            yield (p, i, total_paragraphs, "paragraphs")

        # Tabloların içi
        total_tables = len(doc.tables)
        for i, table in enumerate(doc.tables):
            for row in table.rows:
                for cell in row.cells:
                    for p in cell.paragraphs:
                        yield (p, i, total_tables, "tables")

        # Header / Footer (section bazlı)

        for section in doc.sections:
            total_section_header_p = len(section.header.paragraphs)
            for i, p in enumerate(section.header.paragraphs):
                yield (p, i, total_section_header_p, "header paragraphs")

            total_section_header_t = len(section.header.tables)
            for i, table in enumerate(section.header.tables):
                for row in table.rows:
                    for cell in row.cells:
                        for p in cell.paragraphs:
                            yield (p, i, total_section_header_t, "header tables")

            total_section_footer_p = len(section.footer.paragraphs)
            for i, p in enumerate(section.footer.paragraphs):
                yield (p, i, total_section_footer_p, "footer paragraphs")

            total_section_footer_t = len(section.footer.tables)
            for i, table in enumerate(section.footer.tables):
                for row in table.rows:
                    for cell in row.cells:
                        for p in cell.paragraphs:
                            yield (p, i, total_section_footer_t, "footer tables")

    def translate_docx_file(self, input_path: str, output_path: str):
        doc = Document(input_path)
        for _ in self.translate_document_paragraphs(doc):
            pass
        doc.save(output_path)

    def translate_docx_req(self, input_bytes: BytesIO):
        doc = Document(input_bytes)
        for progress in self.translate_document_paragraphs(doc):
            yield ("progress", progress)

        buffer = BytesIO()
        doc.save(buffer)
        yield ("result", buffer)


def get_text_generator(generator_type) -> DocTranslator:
    dt = _registry.get(generator_type)
    if dt is None:
        with _lock:
            dt = _registry.get(generator_type)
            if dt is None:
                dt = DocTranslator(generator_type)
                _registry[generator_type] = dt
    return dt


def get_translation_model_path(translation_type):
    """Resolve an allowlisted environment-backed local translation model."""

    models = {
        "tr2en": settings.WORD_TRANSLATION_TR_EN_MODEL,
        "en2tr": settings.WORD_TRANSLATION_EN_TR_MODEL,
    }
    model_path = models.get(translation_type)
    if not model_path:
        raise ValueError("Unsupported translate type.")
    return str(model_path)
