# -*- coding: utf-8 -*-
"""diff_sections_19_11.py — досье по простате против двух досье по ОМЛ.

Смысл: прилётка по простате прошла с флагом «идентичность не определена». Надо
отделить два объяснения — сломанный контур (тогда это потеря того, что работало)
или конкретный живой отказ источника (тогда контур цел). Для этого сравниваем
одинаковые секции трёх бесплатных досье. Артефакты ОМЛ лежат в файлах 02_*:
файлы 03_* — снимки пересчёта конвейера текущим кодом, секций движка в них нет.
"""
import json
from pathlib import Path

КОРЕНЬ = Path("C:/Users/Admin/Documents/Qoder/2026-11-14/9d4ba4b0")
файлы = [
    ("ОМЛ базовый слой", КОРЕНЬ / "leukemia_rerun_19_11" / "02_досье_базовый_слой_062504.json"),
    ("ОМЛ с волнами", КОРЕНЬ / "leukemia_rerun_19_11" / "02_досье_с_волнами_063520.json"),
    ("ПРОСТАТА прилётка", КОРЕНЬ / "prostate_prep_19_11" / "12_ПРОЛЁТ_ПРОСТАТА.json"),
]


def кандидаты_движка(до):
    """Достаёт из артефакта тела ответов движка: у ОМЛ это список кандидатов."""
    узел = до.get("тело", до) if isinstance(до, dict) else до
    if isinstance(узел, dict) and isinstance(узел.get("sections"), dict):
        return [узел]
    если_список = []
    if isinstance(узел, list):
        for элемент in узел:
            if isinstance(элемент, dict) and isinstance(элемент.get("sections"), dict):
                если_список.append(элемент)
            else:
                вложенный = элемент.get("тело") if isinstance(элемент, dict) else None
                if isinstance(вложенный, dict) and isinstance(вложенный.get("sections"), dict):
                    если_список.append(вложенный)
    return если_список


for метка, путь in файлы:
    if not путь.exists():
        print(f"=== {метка}: ФАЙЛА НЕТ {путь.name}")
        continue
    до = json.loads(путь.read_text(encoding="utf-8"))
    тела = кандидаты_движка(до)
    if not тела:
        верх = list(до)[:8] if isinstance(до, dict) else f"список {len(до)}"
        print(f"=== {метка}: секций движка нет, верхний уровень {верх}")
        continue
    print(f"=== {метка} | {путь.name} | {путь.stat().st_size} байт | досье движка: {len(тела)}")
    for номер, тело in enumerate(тела, 1):
        секции = тело["sections"]
        print(f"    [{номер}] статус={тело.get('status')} секций={len(секции)} "
              f"расход={тело.get('cost_usd')} вход={json.dumps(тело.get('input'), ensure_ascii=False)[:150]}")
        for имя in sorted(секции):
            с = секции[имя]
            if not isinstance(с, dict):
                continue
            строка = f"        {имя:14s} state={с.get('state')}"
            for ключ in ("reason", "disease_resolved", "count", "total", "n"):
                if ключ in с:
                    строка += f" {ключ}={str(с[ключ])[:80]}"
            print(строка)
            for ключ in ("bases", "per_basis"):
                if isinstance(с.get(ключ), dict):
                    print("            ", {k: (v.get("state") if isinstance(v, dict) else str(v)[:16])
                                           for k, v in с[ключ].items()})
            for ключ, значение in с.items():
                if isinstance(значение, list) and ключ not in ("bases", "per_basis"):
                    print(f"            список {ключ}: {len(значение)}")
