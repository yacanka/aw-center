from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock

from django.test import SimpleTestCase
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from word.service.translator import DocTranslator


class WordTranslationTests(SimpleTestCase):
    def setUp(self):
        self.translator = object.__new__(DocTranslator)

    def translate(self, doc):
        stream = BytesIO()
        doc.save(stream)
        stream.seek(0)
        _, output = list(self.translator.translate_docx_req(stream))[-1]
        return Document(output)

    def test_translates_normal_sentences_around_simple_fields_and_multiparagraph_toc(self):
        doc = Document()
        sentence = doc.add_paragraph("The update was successful. ")
        date = OxmlElement("w:fldSimple")
        date.set(qn("w:instr"), "DATE")
        result = OxmlElement("w:r")
        value = OxmlElement("w:t")
        value.text = "2 December"
        result.append(value)
        date.append(result)
        sentence._p.append(date)
        sentence.add_run(" Last update.")
        toc = doc.add_paragraph()
        begin = OxmlElement("w:fldChar")
        begin.set(qn("w:fldCharType"), "begin")
        toc.add_run()._r.append(begin)
        instr = OxmlElement("w:instrText")
        instr.text = "TOC"
        toc.add_run()._r.append(instr)
        separate = OxmlElement("w:fldChar")
        separate.set(qn("w:fldCharType"), "separate")
        toc.add_run()._r.append(separate)
        toc.add_run("First entry")
        doc.add_paragraph("Second entry")
        end = OxmlElement("w:fldChar")
        end.set(qn("w:fldCharType"), "end")
        doc.add_paragraph().add_run()._r.append(end)
        doc.add_paragraph("Normal sentence.")
        self.translator.translate_text = str.upper
        result = self.translate(doc)
        self.assertEqual(result.paragraphs[0].runs[0].text, "THE UPDATE WAS SUCCESSFUL. ")
        self.assertEqual(result.paragraphs[0].runs[-1].text, " LAST UPDATE.")
        self.assertEqual(result.paragraphs[0]._p.xpath(".//w:fldSimple//w:t")[0].text, "2 December")
        self.assertEqual(result.paragraphs[1].text, "First entry")
        self.assertEqual(result.paragraphs[2].text, "Second entry")
        self.assertEqual(result.paragraphs[-1].text, "NORMAL SENTENCE.")

    def test_every_token_of_a_long_table_cell_reaches_the_model(self):
        doc = Document()
        cell = doc.add_table(rows=1, cols=1).cell(0, 0)
        cell.text = "x" * 1230 + " TAIL"
        tokenizer = Mock(model_max_length=512)
        tokenizer.encode.side_effect = lambda text, **_: list(map(ord, text))
        tokenizer.num_special_tokens_to_add.return_value = 1
        tokenizer.prepare_for_model.side_effect = lambda ids, prepend_batch_axis, **_: {
            "input_ids": [ids + [0]] if prepend_batch_axis else ids + [0],
        }
        tokenizer.decode.side_effect = lambda ids, **_: "".join(map(chr, ids[:-1]))
        self.translator.tokenizer = tokenizer
        self.translator.model = Mock(config=SimpleNamespace(max_position_embeddings=512))
        self.translator.model.generate.side_effect = lambda input_ids: input_ids
        translated = self.translate(doc).tables[0].cell(0, 0).text
        self.assertEqual(translated.replace(" ", ""), cell.text.replace(" ", ""))
        self.assertTrue(translated.endswith("TAIL"))
        lengths = [len(call.kwargs["input_ids"][0]) for call in self.translator.model.generate.call_args_list]
        self.assertEqual(lengths, [512, 512, 214])
