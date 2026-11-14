# -*- coding: utf-8 -*-
"""Пакетный запуск математических работ 61/64/65 и настоящей FFmpeg-работы."""
import argparse
from app import reporting
from app import lab61,lab64,lab65,lab_ffmpeg,lab_audacity,lab_itu500


def _sizes(s):
    return [tuple(map(int,item.lower().replace('×','x').split('x'))) for item in s.split(';') if item.strip()]


def main():
    p=argparse.ArgumentParser(description='Полный протокол лабораторной: python batch.py --lab FFmpeg ...')
    p.add_argument('--lab',choices=('61','64','65','FFmpeg','Audacity','ITU500'),required=True)
    p.add_argument('--group-results',nargs='+',help='CSV результатов группы для сравнения')
    p.add_argument('--student-name',default='')
    p.add_argument('--student-group',default='')
    p.add_argument('--brigade',default='')
    p.add_argument('--report-template',help='Пользовательский шаблон Markdown')
    p.add_argument('--report-notes',help='JSON: hypothesis, observations, conditions, conclusions, answers, sources')
    p.add_argument('--refresh-report',help='Папка отчёта: обновить MD без повторного расчёта')
    p.add_argument('--image');p.add_argument('--image2');p.add_argument('--image-352')
    p.add_argument('--source');p.add_argument('--nearest');p.add_argument('--bicubic')
    p.add_argument('--factor',type=int,default=4);p.add_argument('--a',type=int);p.add_argument('--b',type=int)
    p.add_argument('--home-variant',type=int,default=1)
    p.add_argument('--timing-repeats',type=int,default=10)
    p.add_argument('--seed',type=int,default=42)
    p.add_argument('--noise-interpretation',choices=('variance_fraction','std_fraction'),default='variance_fraction')
    p.add_argument('--output')
    p.add_argument('--music',help='WAV/FLAC без потерь (Audacity)')
    p.add_argument('--reference',help='Исходное изображение (ITU500)')
    p.add_argument('--tested',help='Тестовая версия или пусто (ITU500)')
    p.add_argument('--distortion',default='Gaussian blur',choices=['Gaussian blur','JPEG'])
    p.add_argument('--radius',type=float,default=1.5)
    p.add_argument('--quality',type=int,default=50)
    p.add_argument('--duration',type=float,default=12.)
    p.add_argument('--codec',default='MP3',choices=['MP3','AAC','Vorbis','AC3'])
    p.add_argument('--bitrates',default='320;160;80;40;20')
    p.add_argument('--codec-rate',type=int,default=0,help='0 — исходная частота музыки/шума')
    p.add_argument('--no-noise',action='store_true')
    p.add_argument('--ffmpeg',default='ffmpeg');p.add_argument('--ffprobe',default='ffprobe')
    p.add_argument('--codecs',default='AV1;H.265;H.264;MPEG-2')
    p.add_argument('--resolutions',default='4096x2160;2560x1440;1920x1080;1280x720;854x480')
    p.add_argument('--bitrate-resolutions',default='4096x2160;1920x1080;1280x720')
    p.add_argument('--multipliers',default='3;1;0.5;0.25;0.05')
    p.add_argument('--bitrate-bps',type=int,default=8_000_000)
    args=p.parse_args()
    cfg={key:value for key,value in vars(args).items() if value is not None}
    cfg['image_352']=cfg.pop('image_352',None)
    cfg.pop('lab',None)
    import json
    from pathlib import Path
    if args.report_notes:
        cfg['report_notes']=json.loads(Path(args.report_notes).read_text(encoding='utf-8'))
    if args.refresh_report:
        from app.report_sources import report_folders, load_context
        folders=report_folders(args.refresh_report)
        if len(folders)!=1:p.error('Найдено несколько отчётов: укажите папку конкретного запуска')
        root=folders[0]
        context=load_context(root,args.lab)
        updates={k:v for k,v in cfg.items() if k in ('student_name','student_group','brigade','report_template','report_notes','group_results') and v}
        print(reporting.generate_report(root,{**context['config'],**updates},args.lab,context))
        return 0
    if args.lab=='61':
        if args.image and not args.bicubic:cfg['bicubic']=args.image
        fn=lab61.run_all
    elif args.lab=='64':fn=lab64.run_all
    elif args.lab=='65':fn=lab65.run_all
    elif args.lab=='Audacity':
        cfg['bitrates']=[int(v.strip()) for v in args.bitrates.split(';') if v.strip()]
        cfg['use_noise']=not args.no_noise
        cfg.pop('no_noise',None)
        if not args.music and args.no_noise:p.error('Для Audacity нужен WAV/FLAC или включённый белый шум')
        fn=lab_audacity.run_all
    elif args.lab=='ITU500':
        if not args.reference:p.error('ITU500: обязательно --reference image.png')
        # Баллы сознательно собираются только у реальных наблюдателей в GUI.
        fn=lab_itu500.run_all
    else:
        if not args.source:p.error('FFmpeg: обязательно --source "4k_video.mkv"')
        cfg['codecs']=[x.strip() for x in args.codecs.split(';') if x.strip()]
        cfg['resolutions']=_sizes(args.resolutions)
        cfg['bitrate_resolutions']=_sizes(args.bitrate_resolutions)
        cfg['multipliers']=[float(x) for x in args.multipliers.split(';') if x.strip()]
        fn=lab_ffmpeg.run_all
    result=reporting.run_with_report(fn,cfg,args.lab,progress=lambda s:print(s,flush=True))
    print('\nГотово:',result['folder'])
    return 0


if __name__=='__main__':raise SystemExit(main())
