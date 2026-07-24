"""
Compatibilidad con el código existente.

Convierte los rangos GTO PUROS (ranges_gto.py) al formato viejo
para que el resto del sistema funcione sin cambios mayores.

Nuevo: además expone funciones para acceder a las FRECUENCIAS MIXED.
"""

from core.ranges_gto import (
    RFI as RFI_GTO,
    VS_RFI as VS_RFI_GTO,
    VS_3BET as VS_3BET_GTO,
    VS_4BET as VS_4BET_GTO,
    SQUEEZE as SQUEEZE_GTO,
)


def _compat_range(gto_range: dict, threshold: int = 50) -> dict:
    """
    Convierte un rango GTO con mixed_freq al formato viejo (listas).

    Manos en mixed_freq:
    - freq >= 70: pasan a la lista de la acción principal
    - 30-69: quedan en 'mixed' (lista vieja)
    - <30: se ignoran (fold mayormente)

    Esto preserva la lógica del advisor viejo pero usa los datos GTO.
    """
    result = {}
    for key, val in gto_range.items():
        if isinstance(val, list):
            result[key] = list(val)
        elif key == 'mixed_freq':
            pass  # Handled below

    # mixed_freq: distribuir según frecuencia
    mixed_freq = gto_range.get('mixed_freq', {})
    primary_action = _detect_primary_action(gto_range)
    mixed_list = []

    for hand, freq in mixed_freq.items():
        if freq >= 70:
            # Frecuencia alta → pasa a la categoría principal como pura
            if primary_action in result:
                result[primary_action].append(hand)
        elif freq >= 30:
            # Mixed verdadero
            mixed_list.append(hand)
        # else: fold (no se incluye)

    if mixed_list:
        result['mixed'] = mixed_list

    # Mantener mixed_freq para uso por código nuevo
    result['mixed_freq'] = mixed_freq

    return result


def _detect_primary_action(gto_range: dict) -> str:
    """Detecta cuál es la acción principal (raise/3bet/etc) del rango."""
    # Prioridad: value, 3bet_value, 4bet_value, 5bet_jam
    for key in ['value', '3bet_value', '4bet_value', '5bet_jam', 'call']:
        if key in gto_range and isinstance(gto_range[key], list):
            return key
    return 'value'


def _infer_mixed_action(hand: str, gto_range: dict) -> str:
    """
    Infiere qué acción debería tener una mano en mixed_freq según su tipo.

    Reglas:
    - Si el rango es RFI (tiene 'value'): siempre 'value' (raise/fold)
    - Si el rango es VS_RFI: distinguir entre 3bet_value, 3bet_bluff, call
    - Si el rango es VS_3BET: distinguir entre 4bet_value, 4bet_bluff, call
    - Si el rango es VS_4BET: 5bet_jam o call
    - Si el rango es SQUEEZE: value o bluff
    """
    # Para RFI, solo hay raise/fold, así que primary es 'value'
    if 'value' in gto_range and '3bet_value' not in gto_range and '4bet_value' not in gto_range:
        return 'value'

    # Para SQUEEZE
    if 'value' in gto_range and 'bluff' in gto_range:
        if _is_premium(hand):
            return 'value'
        elif _is_bluff_candidate(hand):
            return 'bluff'
        return 'value'

    # Para VS_3BET: 4bet vs call
    if '4bet_value' in gto_range:
        if _is_premium(hand):
            return '4bet_value'
        elif _is_4bet_bluff_candidate(hand):
            return '4bet_bluff'
        return 'call'

    # Para VS_4BET: 5bet o call
    if '5bet_jam' in gto_range:
        if _is_premium(hand):
            return '5bet_jam'
        return 'call'

    # Para VS_RFI (caso más común): 3bet_value vs 3bet_bluff vs call
    if '3bet_value' in gto_range:
        if _is_premium(hand):
            return '3bet_value'
        elif _is_3bet_bluff_candidate(hand):
            return '3bet_bluff'
        return 'call'

    return 'value'


# Heurísticas: qué tipo de mano es cada combo

_PREMIUM_HANDS = {'AA','KK','QQ','JJ','TT','99','AKs','AKo','AQs','AQo','AJs','KQs'}

def _is_premium(hand: str) -> bool:
    """Manos premium que se juegan agresivas (value 3-bet/4-bet/5-bet jam)."""
    return hand in _PREMIUM_HANDS


def _is_3bet_bluff_candidate(hand: str) -> bool:
    """Manos típicas de 3-bet bluff: A bajos suited, suited connectors selectos."""
    # A bajos suited con blockers (bloquean AA, AK)
    if hand in {'A5s','A4s','A3s','A2s'}: return True
    # Suited broadways como bluff selectos (cuando no son value)
    if hand in {'KJs','KTs','QJs','QTs','JTs'}: return True
    # Suited connectors medios (pueden ser bluff vs late position)
    if hand in {'T9s','98s','87s','76s','65s','54s'}: return True
    # Suited K2-K9 medios (raros)
    if hand in {'K9s','K8s'}: return True
    return False


def _is_4bet_bluff_candidate(hand: str) -> bool:
    """Manos típicas de 4-bet bluff: blockers fuertes."""
    # A bajos suited (bloquean AA, AK del rival)
    if hand in {'A5s','A4s','A3s','A2s'}: return True
    # K alto suited (bloquea KK, AK)
    if hand in {'KJs','KTs'}: return True
    return False


def _is_bluff_candidate(hand: str) -> bool:
    """Para squeeze: bluff candidates típicos."""
    if hand in {'A5s','A4s','A3s','A2s','KJs','KTs','QJs','JTs'}: return True
    return False


# Convertir todos los rangos, aplicando overrides si existen
def _build_with_overrides(category_name: str, base_dict: dict) -> dict:
    """Construye el dict final aplicando overrides al base."""
    try:
        from core.ranges_editor import load_overrides
        overrides = load_overrides().get(category_name, {})
    except Exception:
        overrides = {}

    result = {}
    # Recorrer todas las keys del base
    for key, rd in base_dict.items():
        if key in overrides:
            # Usar el override (ya está en formato ranges_gto)
            result[key] = _compat_range(overrides[key])
        else:
            result[key] = _compat_range(rd)

    # Agregar keys que solo están en overrides (nuevas)
    for key in overrides:
        if key not in result:
            result[key] = _compat_range(overrides[key])

    return result


RFI = _build_with_overrides('RFI', RFI_GTO)
VS_RFI = _build_with_overrides('VS_RFI', VS_RFI_GTO)
VS_3BET = _build_with_overrides('VS_3BET', VS_3BET_GTO)
VS_4BET = _build_with_overrides('VS_4BET', VS_4BET_GTO)
SQUEEZE = _build_with_overrides('SQUEEZE', SQUEEZE_GTO)


def reload_ranges():
    """Recarga los rangos desde los overrides (después de editarlos)."""
    global RFI, VS_RFI, VS_3BET, VS_4BET, SQUEEZE
    RFI = _build_with_overrides('RFI', RFI_GTO)
    VS_RFI = _build_with_overrides('VS_RFI', VS_RFI_GTO)
    VS_3BET = _build_with_overrides('VS_3BET', VS_3BET_GTO)
    VS_4BET = _build_with_overrides('VS_4BET', VS_4BET_GTO)
    SQUEEZE = _build_with_overrides('SQUEEZE', SQUEEZE_GTO)


# Funciones nuevas para acceso a frecuencias

def classify_hand_in_range(hand: str, range_dict: dict) -> dict:
    """Retorna {'in_range', 'role', 'action'}.

    Si la mano está en mixed_freq, retorna el rol primario pero marca
    frequency != 100.
    """
    # Primero buscar en mixed_freq
    mixed_freq = range_dict.get('mixed_freq', {})
    if hand in mixed_freq:
        primary = _detect_primary_action(range_dict)
        return {
            'in_range': True,
            'role': primary,
            'action': _role_to_action(primary),
            'frequency': mixed_freq[hand],
        }

    # Luego en listas puras
    for role, hands in range_dict.items():
        if isinstance(hands, list) and hand in hands and role != 'mixed':
            return {'in_range': True, 'role': role, 'action': _role_to_action(role), 'frequency': 100}

    # Compat: mixed list legacy
    if hand in range_dict.get('mixed', []):
        return {'in_range': True, 'role': 'mixed', 'action': 'raise (mixed)', 'frequency': 50}

    return {'in_range': False, 'role': 'fold', 'action': 'fold', 'frequency': 0}


def _role_to_action(role: str) -> str:
    mapping = {
        'value': 'raise',
        'bluff': 'raise',
        'mixed': 'raise (mixed)',
        'call': 'call',
        '3bet_value': '3-bet for value',
        '3bet_bluff': '3-bet bluff',
        '4bet_value': '4-bet for value',
        '4bet_bluff': '4-bet bluff',
        '5bet_jam': '5-bet jam',
        'fold': 'fold',
    }
    return mapping.get(role, role)


def all_hands_in_range(range_dict: dict) -> list:
    """Lista todas las manos del rango, incluyendo mixed."""
    out = set()
    for k, hands in range_dict.items():
        if isinstance(hands, list):
            out.update(hands)
        elif k == 'mixed_freq' and isinstance(hands, dict):
            out.update(hands.keys())
    return list(out)


def get_hand_frequency(scenario: str, hero_pos: str, opp_pos: str, hand: str) -> dict:
    """
    Devuelve info detallada de una mano específica.

    Returns dict con:
      - 'action': 'value' / 'bluff' / 'mixed' / 'call' / 'fold' / etc.
      - 'frequency': frecuencia % en la acción principal (100 si es pura)
      - 'is_mixed': True si está en mixed_freq
    """
    rd = None
    if scenario == 'rfi':
        rd = RFI_GTO.get(hero_pos)
    elif scenario == 'facing_open':
        rd = VS_RFI_GTO.get(f'{hero_pos}_vs_{opp_pos}')
    elif scenario == 'facing_3bet':
        rd = VS_3BET_GTO.get(f'{hero_pos}_vs_{opp_pos}')
    elif scenario == 'facing_4bet':
        rd = VS_4BET_GTO.get(f'{hero_pos}_vs_{opp_pos}')
    elif scenario == 'squeeze':
        rd = SQUEEZE_GTO.get(f'{hero_pos}_squeeze_vs_{opp_pos}')

    if not rd:
        return {'action': 'fold', 'frequency': 0, 'is_mixed': False}

    mixed_freq = rd.get('mixed_freq', {})
    if hand in mixed_freq:
        return {
            'action': _infer_mixed_action(hand, rd),
            'frequency': mixed_freq[hand],
            'is_mixed': True,
            'fold_frequency': 100 - mixed_freq[hand],
        }

    for action_key, hands in rd.items():
        if isinstance(hands, list) and hand in hands:
            return {
                'action': action_key,
                'frequency': 100,
                'is_mixed': False,
            }

    return {'action': 'fold', 'frequency': 0, 'is_mixed': False}
