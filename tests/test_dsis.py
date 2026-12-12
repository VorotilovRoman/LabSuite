import json
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from docx import Document
from PIL import Image
from pptx import Presentation
from app import lab_itu500 as lab, reporting, workflow_actions


class DSIS(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        ref = root/'эталон.png'
        Image.linear_gradient('L').resize((32,32)).convert('RGB').save(ref)
        self.cfg = dict(reference=str(ref), output=str(root), origin='Учебная сцена',
                        display='Монитор 100%', student_name='Автор', radius=3)

    def test_valid_unique_votes_only(self):
        for score in (0, 2.5, 6, True):
            with self.assertRaises(ValueError):
                lab.record_vote(self.cfg,'Н1',score)
        with self.assertRaises(ValueError):
            lab.record_vote(self.cfg,'автор',3)
        lab.record_vote(self.cfg,'Н1',3)
        with self.assertRaises(ValueError):
            lab.record_vote(self.cfg,' н1 ',4)
        original = lab.journal(self.cfg)[0]
        path = Path(self.cfg['output'])/'оценки_наблюдателей.csv'
        lab.io.write_csv(path,[original,original,{**original,'наблюдатель':'Н2','оценка_DSIS':'4.5'}])
        rows, rejected = lab.votes(self.cfg,lab.experiment_id(self.cfg))
        self.assertEqual((len(rows),rejected),(1,2))
        other = {**self.cfg,'radius':9}
        self.assertEqual(lab.votes(other,lab.experiment_id(other)),([],0))
        with self.assertRaises(ValueError):
            lab.record_vote({**other,'shown_pair':lab.experiment_id(self.cfg)},'Н2',5)

    def test_session_reports(self):
        def run(fn=lab.run_all, **kwargs):
            result = reporting.run_with_report(fn,{**self.cfg,**kwargs},'ITU500')
            root = Path(result['folder'])
            data = json.loads((root/'условия_и_статистика.json').read_text())
            doc = Document(root/'ОТЧЕТ.docx')
            self.assertEqual(len(doc.inline_shapes),2)
            self.assertIn('Учебная сцена', doc.tables[1].cell(6,1).text)
            return root, data, Path(result['report']).read_text()
        root, data, md = run()
        self.assertIn('Оценки пока не получены',md)
        self.assertIsNone(data['статистика'])
        deck = Presentation(root/'DSIS_I.pptx')
        self.assertEqual(len(deck.slides),6)
        self.assertEqual([s._element.xpath('./p:transition/@advTm') for s in deck.slides],
                         [[],['10000'],['3000'],['10000'],['11000'],[]])
        root, data, md = run(workflow_actions.manual_vote,observer='Н1',score=5,confirmed=True)
        self.assertEqual((data['перенесено'],data['голосов_вне_интервала']),(1,0))
        self.assertIsNone(data['статистика']['S'])
        self.assertNotIn('NaN',md)
        lab.record_vote(self.cfg,'Н2',4,late=True)
        lab.record_vote(self.cfg,'Н3',3)
        root, data, md = run()
        self.assertEqual(data['статистика']['S'],1)
        self.assertEqual(data['голосов_вне_интервала'],1)
        self.assertIn('4.000 из 5 при N = 3',md)
        self.assertIn('Минимум по числу ответов набран',md)
        self.assertIn('4.000 из 5',reporting.generate_report(root,self.cfg,'ITU500').read_text())
