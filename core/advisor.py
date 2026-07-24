"""
Motor del GTO Advisor.

Dada una situación (escenario, posiciones, mano), devuelve:
- Acción recomendada
- Rol de la mano (value/bluff/mixed)
- Explicación pedagógica
- Plan postflop sugerido si aplica

Escenarios soportados:
- rfi: vos sos el primero en abrir
- facing_open: alguien abrió antes que vos
- facing_3bet: vos abriste, te 3-betearon
- facing_4bet: vos hiciste 3-bet, te 4-betearon
- squeeze: alguien abrió, alguien pagó, vos podés 3-betear
"""

from core import ranges_advanced as _ra
from core.ranges_advanced import classify_hand_in_range


def _ranges():
    """Devuelve los rangos actuales (siempre frescos, con overrides)."""
    return _ra.RFI, _ra.VS_RFI, _ra.VS_3BET, _ra.VS_4BET, _ra.SQUEEZE


def advise(scenario: str, hero_pos: str, hero_hand: str,
           opener_pos: str = None, threebetter_pos: str = None,
           fourbetter_pos: str = None) -> dict:
    """
    Función central del advisor.

    Returns: {
        'action': str,          # 'fold', 'raise', 'call', '3-bet', '4-bet', '5-bet jam'
        'role': str,            # 'value', 'bluff', 'mixed', 'call', 'fold'
        'in_range': bool,
        'explanation': str,
        'postflop_plan': str,   # qué hacer postflop si te pagan
        'key_concept': str,     # principio educativo
        'frequency': int,       # % de la acción primaria (100 si pura)
    }
    """

    response = _advise_internal(scenario, hero_pos, hero_hand,
                                opener_pos, threebetter_pos, fourbetter_pos)

    # Inyectar frequency desde get_hand_frequency
    from core.ranges_advanced import get_hand_frequency
    opp_pos = opener_pos or threebetter_pos or fourbetter_pos
    freq_info = get_hand_frequency(scenario, hero_pos, opp_pos, hero_hand)
    response['frequency'] = freq_info.get('frequency', 100)
    response['is_mixed'] = freq_info.get('is_mixed', False)
    if freq_info.get('is_mixed'):
        response['fold_frequency'] = freq_info.get('fold_frequency', 0)

    return response


def _advise_internal(scenario: str, hero_pos: str, hero_hand: str,
                     opener_pos: str = None, threebetter_pos: str = None,
                     fourbetter_pos: str = None) -> dict:
    # Obtener rangos frescos (con overrides aplicados)
    RFI, VS_RFI, VS_3BET, VS_4BET, SQUEEZE = _ranges()

    # === ESCENARIO 1: RFI (primero en abrir) ===
    if scenario == 'rfi':
        if hero_pos not in RFI:
            return _unknown_position(hero_pos)
        result = classify_hand_in_range(hero_hand, RFI[hero_pos])
        return _build_rfi_response(hero_pos, hero_hand, result)

    # === ESCENARIO 2: facing_open (alguien abrió antes) ===
    if scenario == 'facing_open':
        if not opener_pos:
            return _missing_param('opener_pos')
        key = f'{hero_pos}_vs_{opener_pos}'
        if key not in VS_RFI:
            return _unknown_situation(key)
        result = classify_hand_in_range(hero_hand, VS_RFI[key])
        return _build_facing_open_response(hero_pos, opener_pos, hero_hand, result)

    # === ESCENARIO 3: facing_3bet (vos abriste, te 3-betearon) ===
    if scenario == 'facing_3bet':
        if not threebetter_pos:
            return _missing_param('threebetter_pos')
        key = f'{hero_pos}_vs_{threebetter_pos}'
        if key not in VS_3BET:
            return _unknown_situation(key)
        result = classify_hand_in_range(hero_hand, VS_3BET[key])
        return _build_facing_3bet_response(hero_pos, threebetter_pos, hero_hand, result)

    # === ESCENARIO 4: facing_4bet (te 4-betearon después de tu 3-bet) ===
    if scenario == 'facing_4bet':
        if not fourbetter_pos:
            return _missing_param('fourbetter_pos')
        key = f'{hero_pos}_vs_{fourbetter_pos}'
        if key not in VS_4BET:
            return _unknown_situation(key)
        result = classify_hand_in_range(hero_hand, VS_4BET[key])
        return _build_facing_4bet_response(hero_pos, fourbetter_pos, hero_hand, result)

    # === ESCENARIO 5: squeeze (alguien abrió, alguien pagó) ===
    if scenario == 'squeeze':
        if not opener_pos:
            return _missing_param('opener_pos')
        key = f'{hero_pos}_squeeze_vs_{opener_pos}'
        if key not in SQUEEZE:
            return _unknown_situation(key)
        result = classify_hand_in_range(hero_hand, SQUEEZE[key])
        return _build_squeeze_response(hero_pos, opener_pos, hero_hand, result)

    return {'action': '?', 'role': '?', 'in_range': False,
            'explanation': f'Escenario desconocido: {scenario}'}


# ============================================================
# RESPONSE BUILDERS — Cada escenario con explicación pedagógica
# ============================================================

def _build_rfi_response(pos, hand, result):
    if not result['in_range']:
        return {
            'action': 'FOLD',
            'role': 'fold',
            'in_range': False,
            'explanation': f'{hand} no está en el rango de apertura de {pos}. Foldea.',
            'postflop_plan': '',
            'key_concept': 'Disciplina preflop: el 80% del éxito viene de elegir bien qué manos jugar desde cada posición.',
        }

    role = result['role']
    if role == 'value':
        return {
            'action': 'RAISE',
            'role': 'value',
            'in_range': True,
            'explanation': f'{hand} es VALUE en {pos}. Abrí 2-2.5bb. Manos fuertes que querés inflar el pot.',
            'postflop_plan': 'Postflop: si te pagan, cbeteás en boards que favorecen tu rango (A-high, K-high, paired altos).',
            'key_concept': f'Tu rango desde {pos} debe ser polarizado: manos con showdown value (pares, broadways) + suited connectors con playability.',
        }
    if role == 'mixed':
        return {
            'action': 'RAISE / FOLD (50/50)',
            'role': 'mixed',
            'in_range': True,
            'explanation': f'{hand} en {pos} es MIXED. La mitad de las veces abrís, la mitad foldeás. En la práctica: abrí si tenés buena posición postflop, los rivales son fish, o sos card-dead.',
            'postflop_plan': 'Si abrís: jugá cuidadosamente postflop, no overplayes esta mano marginal.',
            'key_concept': 'Las manos MIXED son de frecuencia: jugar siempre o nunca crea un rango explotable.',
        }
    return _generic_response(result)


def _build_facing_open_response(hero_pos, opener_pos, hand, result):
    if not result['in_range']:
        return {
            'action': 'FOLD',
            'role': 'fold',
            'in_range': False,
            'explanation': f'{hand} no defiende vs {opener_pos} open desde {hero_pos}. Foldea.',
            'postflop_plan': '',
            'key_concept': 'No defiendas demasiado ancho. Cada call cuesta plata real.',
        }

    role = result['role']
    if role == '3bet_value':
        return {
            'action': '3-BET',
            'role': 'value',
            'in_range': True,
            'explanation': f'{hand} es 3-BET VALUE vs {opener_pos}. Sizing ~3x (in position) o 3.5-4x (out of position). Querés que pague con peor.',
            'postflop_plan': 'Postflop: cbeteás casi siempre en flops A-high o K-high. Con QQ/JJ cuidado en flops overcards.',
            'key_concept': 'Value 3-bet = manos que dominan el rango de call del rival. AKs > AQs > AJs > 99/TT en spot tight, etc.',
        }
    if role == '3bet_bluff':
        return {
            'action': '3-BET BLUFF',
            'role': 'bluff',
            'in_range': True,
            'explanation': f'{hand} es 3-BET BLUFF (light) vs {opener_pos}. Estás representando AA/KK/AK. Las manos con blockers (A5s tiene un A) y playability (s.c.) son ideales.',
            'postflop_plan': '⚠️ POSTFLOP: NO te enamores del flop. Si te pagan, cbet en boards favorables (A-high, K-high), check-fold en boards que no encajan con tu rango de value (boards bajos conectados).',
            'key_concept': 'Tu rango de 3-bet bluff debe tener BLOCKERS (cartas que reducen los combos de value del rival) + PLAYABILITY (suited, conexión).',
        }
    if role == 'call':
        return {
            'action': 'CALL',
            'role': 'call',
            'in_range': True,
            'explanation': f'{hand} es FLAT CALL vs {opener_pos} open desde {hero_pos}. Manos que se realizan bien postflop pero no son lo suficientemente fuertes para 3-bet.',
            'postflop_plan': 'Postflop: jugás el pot pasivamente. Setminer con pares, semibluffeás draws en posición, foldeás muchas hojas.',
            'key_concept': 'Flat call: estás invitando a más jugadores al pot y dejando el lead al opener. Conviene en posición o con manos que realizan equity bien (suited connectors, suited Aces).',
        }
    return _generic_response(result)


def _build_facing_3bet_response(hero_pos, threebetter_pos, hand, result):
    if not result['in_range']:
        return {
            'action': 'FOLD',
            'role': 'fold',
            'in_range': False,
            'explanation': f'Abriste {hero_pos}, te 3-beteó {threebetter_pos}, tenés {hand}. Foldea: no hay equity ni implied odds suficientes.',
            'postflop_plan': '',
            'key_concept': 'Vs 3-bet, el pot está hinchado. Sin equity clara, foldea sin culpa. Open-fold es la decisión más común vs 3-bet.',
        }

    role = result['role']
    if role == '4bet_value':
        return {
            'action': '4-BET',
            'role': 'value',
            'in_range': True,
            'explanation': f'{hand} es 4-BET VALUE vs {threebetter_pos}. Sizing ~2.2x el 3-bet. Querés meter plata con tu mano fuerte.',
            'postflop_plan': 'Si te jamea (5-bet): call con AA/KK, fold el resto a veces. Postflop: cbeteás casi siempre.',
            'key_concept': '4-bet value = manos que ganan dinero contra el rango de 5-bet jam del rival (AA, KK, AK). QQ/JJ son borderline.',
        }
    if role == '4bet_bluff':
        return {
            'action': '4-BET BLUFF',
            'role': 'bluff',
            'in_range': True,
            'explanation': f'{hand} es 4-BET BLUFF vs {threebetter_pos}. Las manos con blockers a AK/AA (A5s tiene un A) son ideales. Estás representando AA/KK/AK.',
            'postflop_plan': '⚠️ Si te jamean (5-bet): FOLD. Si pagan el 4-bet: cbeteás en boards A-high o K-high, foldeás en boards bajos.',
            'key_concept': '4-bet bluff requiere folding equity alta. En NL2-NL10 funcionan poco: los rivales pagan demasiado. Usá con cuidado.',
        }
    if role == 'call':
        return {
            'action': 'CALL',
            'role': 'call',
            'in_range': True,
            'explanation': f'{hand} es CALL vs 3-bet desde {threebetter_pos}. Manos que tienen equity pero no son 4-bet (pocket pairs medios, suited broadways).',
            'postflop_plan': 'Postflop: jugás el pot pasivamente. Pocket pairs buscan set, suited broadways buscan top pair good kicker.',
            'key_concept': 'Vs 3-bet: tu rango de call debe realizarse bien. Pares medios setmining, suited connectors NO (no realizás bien en pots inflados OOP).',
        }
    return _generic_response(result)


def _build_facing_4bet_response(hero_pos, fourbetter_pos, hand, result):
    """El escenario CRÍTICO: te 4-betearon después de tu 3-bet."""
    if not result['in_range']:
        return {
            'action': 'FOLD',
            'role': 'fold',
            'in_range': False,
            'explanation': f'Hiciste 3-bet desde {hero_pos}, te 4-beteó {fourbetter_pos}, tenés {hand}. **FOLDEA**. Si tu 3-bet fue bluff, este es el momento de soltar.',
            'postflop_plan': '',
            'key_concept': 'El propósito del 3-bet bluff es ganar el pot ahí mismo. Si te 4-betean, la jugada cumplió su rol — terminó. No pagues por curiosidad.',
        }

    role = result['role']
    if role == '5bet_jam':
        return {
            'action': '5-BET JAM (ALL-IN)',
            'role': 'value',
            'in_range': True,
            'explanation': f'{hand} es 5-BET JAM vs {fourbetter_pos}. All in. Tenés equity suficiente vs el rango de call del rival (AA/KK).',
            'postflop_plan': 'No hay postflop, vas all-in preflop.',
            'key_concept': 'El rango de 5-bet jam debe ganar plata contra el rango de call del rival. AA/KK ganan vs todo. AKs gana vs un rango que incluye QQ y AK.',
        }
    if role == 'call':
        return {
            'action': 'CALL',
            'role': 'call',
            'in_range': True,
            'explanation': f'{hand} es CALL vs 4-bet desde {fourbetter_pos}. Tenés equity, pero no suficiente para jamear.',
            'postflop_plan': 'Postflop: SPR muy bajo. Jugás básicamente all-in con cualquier flop favorable. Con QQ/JJ: cuidado si vienen overcards.',
            'key_concept': 'Call vs 4-bet con pocket pairs medios = setmining caro pero rentable si pegás. Con AKo/AQs = jugás board postflop.',
        }
    return _generic_response(result)


def _build_squeeze_response(hero_pos, opener_pos, hand, result):
    if not result['in_range']:
        return {
            'action': 'FOLD',
            'role': 'fold',
            'in_range': False,
            'explanation': f'{hand} desde {hero_pos} con {opener_pos} open + caller. Foldea: el squeeze necesita un rango más apretado que un 3-bet normal.',
            'postflop_plan': '',
            'key_concept': 'Squeeze: hay 2 rivales que pueden seguirte. Tu rango debe ganar más vs el rango combinado de ambos, así que apretás.',
        }

    role = result['role']
    if role == 'value':
        return {
            'action': 'SQUEEZE (3-BET)',
            'role': 'value',
            'in_range': True,
            'explanation': f'{hand} es SQUEEZE VALUE vs {opener_pos} open + caller. Sizing más grande que un 3-bet normal (~3.5-4.5x el open) para foldear al caller.',
            'postflop_plan': 'Si te pagan: cbeteás casi siempre con value. El caller suele tener rango débil-medio.',
            'key_concept': 'El squeeze gana por dos vías: ganás el pot ahí (folding equity de 2 rivales) o jugás postflop con un rango más fuerte que ambos.',
        }
    if role == 'bluff':
        return {
            'action': 'SQUEEZE BLUFF',
            'role': 'bluff',
            'in_range': True,
            'explanation': f'{hand} es SQUEEZE BLUFF vs {opener_pos} open + caller. Las manos con blockers ideales.',
            'postflop_plan': '⚠️ Si te pagan: cbet barato en boards favorables, check-fold en boards que no encajan.',
            'key_concept': 'Squeeze bluff: necesitás que AMBOS rivales foldeen. Por eso usás menos combos que en un 3-bet normal y manos con blockers.',
        }
    return _generic_response(result)


# ============================================================
# Helpers
# ============================================================

def _generic_response(result):
    return {
        'action': result['action'].upper(),
        'role': result['role'],
        'in_range': result['in_range'],
        'explanation': f'Rol: {result["role"]}.',
        'postflop_plan': '',
        'key_concept': '',
    }


def _missing_param(p):
    return {'action': '?', 'role': '?', 'in_range': False,
            'explanation': f'Falta parámetro: {p}'}


def _unknown_position(p):
    return {'action': '?', 'role': '?', 'in_range': False,
            'explanation': f'Posición desconocida: {p}'}


def _unknown_situation(key):
    return {'action': '?', 'role': '?', 'in_range': False,
            'explanation': f'Situación no soportada todavía: {key}. Podría ser un spot raro o falta agregarlo a los rangos.'}
