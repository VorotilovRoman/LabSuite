"""Export the same DSIS-I sequence as the built-in viewer to PowerPoint."""
from pathlib import Path


def export_dsis(reference, tested, destination):
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.oxml.xmlchemy import OxmlElement
    from pptx.util import Inches, Pt
    from PIL import Image
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    for image, seconds, caption in [
            (None, None, 'Субъективная оценка • DSIS I\nЭталон 10 с → серый экран 3 с → тест 10 с.\nЗа следующие 11 с запишите один балл.\n5 — незаметно, 4 — заметно, но не раздражает,\n3 — слегка раздражает, 2 — раздражает, 1 — очень раздражает.\nДля начала нажмите пробел.'),
            (reference, 10, ''), (None, 3, ''),
                                     (tested, 10, ''), (None, 11, 'Оцените искажение: 5 — незаметно; 4 — заметно, но не раздражает;\n3 — немного раздражает; 2 — раздражает; 1 — очень раздражает.\nЗапишите балл и код наблюдателя.'),
            (None, None, 'Показ завершён. Передайте оценку организатору.')]:
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        fill = slide.background.fill; fill.solid(); fill.fore_color.rgb = RGBColor(128, 128, 128)
        if image:
            with Image.open(image) as im: w, h = im.size
            scale = min(prs.slide_width / w, prs.slide_height / h)
            ww, hh = int(w * scale), int(h * scale)
            slide.shapes.add_picture(str(image), (prs.slide_width-ww)//2, (prs.slide_height-hh)//2, width=ww, height=hh)
        elif caption:
            box=slide.shapes.add_textbox(Inches(0.7), Inches(1.3), Inches(12), Inches(5))
            box.text_frame.word_wrap=True
            box.text_frame.text=caption
            for paragraph in box.text_frame.paragraphs:
                paragraph.font.size=Pt(26)
                paragraph.font.color.rgb=RGBColor(0,0,0)
        if seconds is None:continue
        transition = OxmlElement('p:transition')
        transition.set('advClick', '0'); transition.set('advTm', str(seconds * 1000))
        slide._element.insert_element_before(transition, 'p:timing', 'p:extLst')
    prs.save(str(destination))
    return Path(destination)
