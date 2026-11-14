"""Compare group CSVs without changing the individual measurements."""
from collections import defaultdict
from pathlib import Path
import math
import statistics


def combine(paths, destination):
    from .external_ops import read_csv, write_csv
    rows=[]; grouped=defaultdict(list)
    metrics=('PSNR_дБ','SSIM','скорость_кадров_с','кадров_с','fps','время_с')
    for path in paths:
        path=Path(path)
        for row in read_csv(path):
            rows.append({**row,'источник_группы':path.name})
            if row.get('статус') and row['статус']!='OK':continue
            key=(row.get('кодек',''),row.get('разрешение',''),row.get('множитель',''),row.get('целевой_битрейт_бит_с',''))
            for metric in metrics:
                try:value=float(row[metric])
                except (KeyError,TypeError,ValueError):continue
                if math.isfinite(value):grouped[(*key,metric)].append(value)
    if not rows:raise ValueError('В CSV группы нет данных')
    root=Path(destination);root.mkdir(parents=True,exist_ok=True)
    headers=list(dict.fromkeys(k for r in rows for k in r))
    write_csv(root/'группа_исходные.csv',rows,headers)
    summary=[]
    for (codec,resolution,multiplier,bitrate,metric),values in sorted(grouped.items()):
        summary.append({'целевой_битрейт_бит_с':bitrate,'кодек':codec,'разрешение':resolution,'множитель':multiplier,'метрика':metric,
                        'N':len(values),'среднее':statistics.mean(values),'мин':min(values),'макс':max(values)})
    write_csv(root/'группа_сводка.csv',summary)
    return root
