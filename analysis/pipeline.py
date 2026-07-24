"""Pipeline principal: parsea, analiza, guarda."""

from typing import Callable, Optional

from parsing.gg_parser import parse_file
from analysis.preflop import compare_to_gto
from analysis.postflop_deep import analyze_hand_deep
from db import sqlite_store


ProgressCallback = Callable[[dict], None]


def process_file(filepath: str, with_equity: bool = True,
                 progress_callback: Optional[ProgressCallback] = None) -> dict:
    sqlite_store.init_db()
    hands = parse_file(filepath)
    existing_ids = sqlite_store.existing_hand_ids([h.hand_id for h in hands])

    stats = {
        'parsed': len(hands),
        'saved': 0,
        'preflop_decisions': 0,
        'postflop_decisions': 0,
        'skipped_existing': 0,
    }
    if progress_callback:
        progress_callback({
            'event': 'parsed_file',
            'filepath': filepath,
            'parsed': len(hands),
            'stats': dict(stats),
        })

    for idx, hand in enumerate(hands, start=1):
        if hand.hand_id in existing_ids:
            stats['skipped_existing'] += 1
            if progress_callback:
                progress_callback({
                    'event': 'processed_hand',
                    'filepath': filepath,
                    'hand_id': hand.hand_id,
                    'index': idx,
                    'total': len(hands),
                    'skipped': True,
                    'stats': dict(stats),
                })
            continue

        sqlite_store.save_hand(hand, precompute_call_ev=False)
        stats['saved'] += 1

        # Preflop
        analysis = compare_to_gto(hand)
        if analysis:
            sqlite_store.save_preflop_decision(hand.hand_id, analysis)
            stats['preflop_decisions'] += 1

        # Postflop: análisis profundo por línea
        decisions = analyze_hand_deep(hand, with_equity=with_equity)
        for d in decisions:
            sqlite_store.save_deep_decision(hand.hand_id, d)
            stats['postflop_decisions'] += 1

        if progress_callback:
            progress_callback({
                'event': 'processed_hand',
                'filepath': filepath,
                'hand_id': hand.hand_id,
                'index': idx,
                'total': len(hands),
                'skipped': False,
                'stats': dict(stats),
            })

    return stats


def process_files(filepaths: list, with_equity: bool = True,
                  progress_callback: Optional[ProgressCallback] = None) -> dict:
    sqlite_store.init_db()
    total = {
        'parsed': 0,
        'saved': 0,
        'preflop_decisions': 0,
        'postflop_decisions': 0,
        'skipped_existing': 0,
    }
    for fp in filepaths:
        s = process_file(fp, with_equity=with_equity, progress_callback=progress_callback)
        for k in total:
            total[k] += s[k]
    return total
