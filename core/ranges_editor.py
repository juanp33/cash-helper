"""
Sistema de overrides para rangos preflop.

Permite editar los rangos GTO base desde la interfaz web sin tocar el código.
Los cambios se guardan en data/ranges_overrides.json y se aplican automáticamente
sobre RFI, VS_RFI, VS_3BET, VS_4BET, SQUEEZE de ranges_gto.py.

Cada override es independiente: si modificás 'UTG' open, los demás siguen igual.

Formato del archivo JSON:
{
  "RFI": {
    "UTG": {
      "value": ["AA", "KK", ...],
      "bluff": [...],
      "mixed_freq": {"77": 80, ...}
    },
    "MP": {...},
    ...
  },
  "VS_RFI": {
    "BB_vs_UTG": {
      "3bet_value": [...],
      "3bet_bluff": [...],
      "call": [...],
      "mixed_freq": {...}
    },
    ...
  },
  ...
}
"""
import json
import os
from typing import Dict, Optional
from core import ranges_gto

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OVERRIDES_FILE = os.path.join(PROJECT_ROOT, 'data', 'ranges_overrides.json')


def load_overrides() -> Dict:
    """Carga el archivo de overrides. Si no existe, devuelve dict vacío."""
    if not os.path.exists(OVERRIDES_FILE):
        return {}
    try:
        with open(OVERRIDES_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return {}


def save_overrides(overrides: Dict) -> None:
    """Guarda el archivo de overrides."""
    os.makedirs(os.path.dirname(OVERRIDES_FILE), exist_ok=True)
    with open(OVERRIDES_FILE, 'w', encoding='utf-8') as f:
        json.dump(overrides, f, indent=2, ensure_ascii=False)


def get_effective_range(category: str, key: str) -> Dict:
    """
    Devuelve el rango efectivo (override si existe, base si no).

    Args:
        category: 'RFI', 'VS_RFI', 'VS_3BET', 'VS_4BET', 'SQUEEZE'
        key: 'UTG', 'BB_vs_UTG', etc.

    Returns:
        Dict con el rango (value, bluff, mixed_freq, etc.)
    """
    overrides = load_overrides()
    if category in overrides and key in overrides[category]:
        return overrides[category][key]

    # Fallback al rango base
    base_dict = getattr(ranges_gto, category, {})
    return base_dict.get(key, {})


def set_override(category: str, key: str, range_data: Dict) -> None:
    """
    Guarda un override para una categoría/key específica.

    Args:
        category: 'RFI', 'VS_RFI', etc.
        key: 'UTG', 'BB_vs_UTG', etc.
        range_data: Dict con value, bluff, mixed_freq, call, etc.
    """
    overrides = load_overrides()
    if category not in overrides:
        overrides[category] = {}
    overrides[category][key] = range_data
    save_overrides(overrides)


def clear_override(category: str, key: str) -> bool:
    """Elimina un override (vuelve al valor base). Devuelve True si había uno."""
    overrides = load_overrides()
    if category in overrides and key in overrides[category]:
        del overrides[category][key]
        if not overrides[category]:
            del overrides[category]
        save_overrides(overrides)
        return True
    return False


def get_base_range(category: str, key: str) -> Dict:
    """Devuelve el rango base (sin override) de ranges_gto.py."""
    base_dict = getattr(ranges_gto, category, {})
    return base_dict.get(key, {})


def list_keys(category: str) -> list:
    """Lista las keys disponibles en una categoría (incluyendo overrides + base)."""
    base_dict = getattr(ranges_gto, category, {})
    base_keys = set(base_dict.keys())

    overrides = load_overrides()
    override_keys = set(overrides.get(category, {}).keys())

    return sorted(base_keys | override_keys)


# ============================================================
# CONVERSIÓN GRID ↔ DICT (matriz 13x13 ↔ formato ranges_gto.py)
# ============================================================

# Acciones permitidas en cada celda
ACTIONS = {
    'raise': 'value',         # pure raise -> va a 'value' / 'bet_value' / etc.
    'call': 'call',           # pure call
    'fold': None,             # fold (no se incluye en ningún lado)
    'mixed': 'mixed_freq',    # mixed (necesita frecuencia)
}


def grid_to_range_dict(grid: Dict, category: str) -> Dict:
    """
    Convierte un grid {hand: {action, freq?}} al formato de ranges_gto.

    El category determina las keys exactas:
    - RFI: value, bluff, mixed_freq
    - VS_RFI: 3bet_value, 3bet_bluff, call, mixed_freq
    - VS_3BET: 4bet_value, 4bet_bluff, call, mixed_freq
    - VS_4BET: 5bet_jam, call, mixed_freq
    - SQUEEZE: value, bluff, mixed_freq

    Las manos con freq < 100 van a mixed_freq pero también marcamos su acción
    en _mixed_actions para preservar (raise/bluff/call) al reconvertir.
    """
    # Mapeo de "raise/call" a las keys reales según category
    if category == 'RFI':
        raise_key = 'value'
        bluff_key = 'bluff'
        call_key = None
    elif category == 'VS_RFI':
        raise_key = '3bet_value'
        bluff_key = '3bet_bluff'
        call_key = 'call'
    elif category == 'VS_3BET':
        raise_key = '4bet_value'
        bluff_key = '4bet_bluff'
        call_key = 'call'
    elif category == 'VS_4BET':
        raise_key = '5bet_jam'
        bluff_key = None
        call_key = 'call'
    elif category == 'SQUEEZE':
        raise_key = 'value'
        bluff_key = 'bluff'
        call_key = None
    else:
        raise_key = 'value'
        bluff_key = 'bluff'
        call_key = 'call'

    result = {raise_key: [], 'mixed_freq': {}, '_mixed_actions': {}}
    if bluff_key:
        result[bluff_key] = []
    if call_key:
        result[call_key] = []

    for hand, info in grid.items():
        action = info.get('action')
        freq = info.get('freq', 100)

        if action == 'raise':
            if freq < 100:
                result['mixed_freq'][hand] = freq
                result['_mixed_actions'][hand] = 'raise'
            else:
                result[raise_key].append(hand)
        elif action == 'bluff' and bluff_key:
            if freq < 100:
                result['mixed_freq'][hand] = freq
                result['_mixed_actions'][hand] = 'bluff'
            else:
                result[bluff_key].append(hand)
        elif action == 'call' and call_key:
            if freq < 100:
                result['mixed_freq'][hand] = freq
                result['_mixed_actions'][hand] = 'call'
            else:
                result[call_key].append(hand)
        # fold se ignora

    return result


def range_dict_to_grid(range_dict: Dict, category: str) -> Dict:
    """
    Convierte un dict de rango (formato ranges_gto) a grid {hand: {action, freq}}
    para mostrar en la interfaz.
    """
    grid = {}

    # Determinar keys según category
    if category == 'RFI':
        raise_key, bluff_key, call_key = 'value', 'bluff', None
    elif category == 'VS_RFI':
        raise_key, bluff_key, call_key = '3bet_value', '3bet_bluff', 'call'
    elif category == 'VS_3BET':
        raise_key, bluff_key, call_key = '4bet_value', '4bet_bluff', 'call'
    elif category == 'VS_4BET':
        raise_key, bluff_key, call_key = '5bet_jam', None, 'call'
    elif category == 'SQUEEZE':
        raise_key, bluff_key, call_key = 'value', 'bluff', None
    else:
        raise_key, bluff_key, call_key = 'value', 'bluff', 'call'

    for hand in range_dict.get(raise_key, []):
        grid[hand] = {'action': 'raise', 'freq': 100}

    if bluff_key:
        for hand in range_dict.get(bluff_key, []):
            grid[hand] = {'action': 'bluff', 'freq': 100}

    if call_key:
        for hand in range_dict.get(call_key, []):
            grid[hand] = {'action': 'call', 'freq': 100}

    # Mixed_freq: usar _mixed_actions si existe para saber el tipo correcto
    mixed_actions = range_dict.get('_mixed_actions', {})
    for hand, freq in range_dict.get('mixed_freq', {}).items():
        action = mixed_actions.get(hand, 'raise')  # default raise si no hay info
        if hand not in grid:
            grid[hand] = {'action': action, 'freq': freq}
        else:
            grid[hand]['freq'] = freq

    return grid


# ============================================================
# AUTO-DETECCIÓN DE BLUFFS
# ============================================================

# Posiciones que actúan después de cada apertura (potenciales 3-bettors)
POSITIONS_AFTER = {
    'UTG': ['MP', 'CO', 'BTN', 'SB', 'BB'],
    'MP':  ['CO', 'BTN', 'SB', 'BB'],
    'CO':  ['BTN', 'SB', 'BB'],
    'BTN': ['SB', 'BB'],
    'SB':  ['BB'],
}


def _is_classic_bluff_4bet(hand: str) -> bool:
    """
    Manos que típicamente se 4-betean como BLUFF (no value) por sus blockers.

    Lógica clásica:
    - A2s-A5s: bloquean AA + AK + suited wheels para straight outs
    - K9s y peores K-suited: bloquean KK + AK
    """
    if hand in {'A2s', 'A3s', 'A4s', 'A5s'}:
        return True
    if hand in {'K9s', 'K8s', 'K7s', 'K6s', 'K5s'}:
        return True
    return False


# Manos premium nunca son bluff
PREMIUM_HANDS = {'AA', 'KK', 'QQ', 'JJ', 'AKs', 'AKo'}

# Top-pair-good-kicker hands que son value (raise por value) en 3-bets/4-bets
STRONG_VALUE_HANDS = {
    'AA', 'KK', 'QQ', 'JJ', 'TT',
    'AKs', 'AKo', 'AQs', 'AQo', 'KQs',
}


def auto_detect_bluffs_in_raises(category: str, key: str) -> Dict:
    """
    Detecta bluffs en las RAISES (3-bet/4-bet/5-bet) de una situación específica.

    Funciona para VS_RFI, VS_3BET, VS_4BET.

    Heurística:
    - Manos premium (AA, KK, AKs, etc) → SIEMPRE value
    - Blockers clásicos (A2s-A5s, K5s-K9s) → SIEMPRE bluff
    - Manos call vs algunas posiciones pero raise vs otras → mixed, default value
    - Manos que SOLO raisean sin nunca callear → más sospechosas de bluff

    Returns:
      {hand: 'bluff' | 'value'}
    """
    range_dict = get_effective_range(category, key)
    if not range_dict:
        return {}

    # Determinar la key del raise según la categoría
    if category == 'VS_RFI':
        raise_key = '3bet_value'
    elif category == 'VS_3BET':
        raise_key = '4bet_value'
    elif category == 'VS_4BET':
        raise_key = '5bet_jam'
    else:
        return {}

    raise_hands = list(range_dict.get(raise_key, []))
    call_hands = set(range_dict.get('call', []))

    result = {}
    for hand in raise_hands:
        # Premium: siempre value
        if hand in PREMIUM_HANDS or hand in STRONG_VALUE_HANDS:
            result[hand] = 'value'
            continue

        # Blockers clásicos: siempre bluff
        if _is_classic_bluff_4bet(hand):
            result[hand] = 'bluff'
            continue

        # Pocket pairs medios/bajos que raisean (típicamente value-light o bluff)
        # 22-66 que 3-betean son típicamente bluff/squeeze, 77-99 son value light
        if len(hand) == 2 and hand[0] == hand[1]:
            pair_rank = hand[0]
            if pair_rank in ['2', '3', '4', '5', '6']:
                result[hand] = 'bluff'  # Pequeñas son típicamente bluff/squeeze
                continue
            else:
                result[hand] = 'value'
                continue

        # Suited connectors raros como 3-bet: T9s, 98s, 87s, 76s, 65s
        if hand in {'76s', '65s', '54s', '87s', '98s', 'T9s', 'J9s'}:
            result[hand] = 'bluff'
            continue

        # QTs, JTs como 3-bet → bluffs típicos
        if hand in {'QTs', 'JTs', 'T9s'}:
            result[hand] = 'bluff'
            continue

        # Default: value (mano sin clasificación clara → más seguro asumir value)
        result[hand] = 'value'

    return result


def auto_detect_bluffs_rfi(hero_pos: str) -> Dict:
    """
    Detecta bluffs en el rango RFI de hero_pos comparando con sus VS_3BET.

    Heurística mejorada:
      Una mano es BLUFF en el Open si:
        a) Foldea siempre vs 3-bet (no aparece en call ni 4-bet), O
        b) Está clasificada como 4-bet bluff (blockers clásicos: A2s-A5s, K-bajos suited)
        c) Aparece en 4-bet pero NO en call - probablemente es 4-bet bluff porque
           las manos que call vs 3-bet son las "valor real" más débil (88, AQs, etc)

    Returns:
      {hand: 'bluff' | 'value'}
    """
    rfi_range = get_effective_range('RFI', hero_pos)
    if not rfi_range:
        return {}

    # Manos del open
    open_hands = set()
    for h in rfi_range.get('value', []):
        open_hands.add(h)
    for h in rfi_range.get('bluff', []):
        open_hands.add(h)
    for h, freq in rfi_range.get('mixed_freq', {}).items():
        if freq >= 30:
            open_hands.add(h)

    threebetters = POSITIONS_AFTER.get(hero_pos, [])

    result = {}
    for hand in open_hands:
        # Heurística por blockers: A2s-A5s, K-bajos suited son bluff 4-bets clásicos
        is_blocker_bluff = _is_classic_bluff_4bet(hand)

        # Si es premium clásica, value sin importar nada
        if hand in {'AA', 'KK', 'QQ', 'JJ', 'AKs', 'AKo'}:
            result[hand] = 'value'
            continue

        # Contar comportamiento vs los 3-bets
        folds_count = 0
        calls_count = 0
        fourbet_count = 0
        bluff_fourbet_count = 0

        for tb_pos in threebetters:
            key = f'{hero_pos}_vs_{tb_pos}'
            vs3bet = get_effective_range('VS_3BET', key)
            if not vs3bet:
                continue

            in_4bet_value = hand in vs3bet.get('4bet_value', [])
            in_4bet_bluff = hand in vs3bet.get('4bet_bluff', [])
            in_call = hand in vs3bet.get('call', [])
            in_mixed = hand in vs3bet.get('mixed_freq', {})

            if in_call:
                calls_count += 1
            elif in_4bet_value:
                if is_blocker_bluff:
                    # Marcada como 4-bet pero es blocker bluff → cuenta como bluff
                    bluff_fourbet_count += 1
                else:
                    fourbet_count += 1
            elif in_4bet_bluff:
                bluff_fourbet_count += 1
            elif in_mixed:
                freq = vs3bet['mixed_freq'][hand]
                if freq >= 50:
                    calls_count += 1
                else:
                    folds_count += 1
            else:
                folds_count += 1

        # Decisión final
        if is_blocker_bluff:
            # Heurística directa: blockers clásicos son SIEMPRE bluff
            result[hand] = 'bluff'
        elif calls_count == 0 and fourbet_count == 0 and (folds_count > 0 or bluff_fourbet_count > 0):
            # No callea ni 4-betea value vs ningún 3-bet → bluff
            result[hand] = 'bluff'
        elif bluff_fourbet_count > 0 and calls_count == 0 and fourbet_count == 0:
            # Solo 4-betea como bluff y nunca callea → bluff
            result[hand] = 'bluff'
        else:
            result[hand] = 'value'

    return result


def apply_bluff_classification_to_rfi(hero_pos: str) -> Dict:
    """
    Aplica la auto-detección de bluffs al rango RFI de hero_pos.
    Reclasifica manos como bluff donde corresponde.

    Returns:
      {
        'reclassified': N,        # cuántas manos se cambiaron
        'classifications': {...}, # hand → nueva clasificación
      }
    """
    rfi_range = dict(get_effective_range('RFI', hero_pos))  # copia
    classifications = auto_detect_bluffs_rfi(hero_pos)

    # Listas nuevas
    new_value = []
    new_bluff = []
    new_mixed_actions = dict(rfi_range.get('_mixed_actions', {}))

    # Procesar value list
    for hand in rfi_range.get('value', []):
        if classifications.get(hand) == 'bluff':
            new_bluff.append(hand)
        else:
            new_value.append(hand)

    # Procesar bluff list (mantener)
    for hand in rfi_range.get('bluff', []):
        if hand not in new_bluff:
            new_bluff.append(hand)

    # Procesar mixed_freq: actualizar _mixed_actions
    for hand in rfi_range.get('mixed_freq', {}):
        if classifications.get(hand) == 'bluff':
            new_mixed_actions[hand] = 'bluff'
        elif hand not in new_mixed_actions:
            new_mixed_actions[hand] = 'raise'

    new_range = dict(rfi_range)
    new_range['value'] = new_value
    new_range['bluff'] = new_bluff
    new_range['_mixed_actions'] = new_mixed_actions

    # Contar cambios
    original_bluffs = set(rfi_range.get('bluff', []))
    new_bluffs_set = set(new_bluff)
    reclassified = len(new_bluffs_set - original_bluffs)

    return {
        'range': new_range,
        'reclassified': reclassified,
        'classifications': classifications,
    }
