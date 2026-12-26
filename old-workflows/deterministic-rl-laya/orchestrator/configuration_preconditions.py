# Path: orchestrator/configuration_preconditions.py | Purpose: Probe executor configuration guards without mutation.
"""Only an explicit versioned capability response authorizes guarded plans."""

import json


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate capability key')
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError('non-JSON numeric constant: ' + value)


def supports_configuration_preconditions(client) -> bool | None:
    """Return v1 support, explicit lack of support, or unknown on probe failure."""
    try:
        raw = client.command('/layout_executor_capabilities')
        response = json.loads(raw, object_pairs_hook=_unique_object,
                              parse_constant=_reject_constant)
    except Exception:
        return None
    if not isinstance(response, dict):
        return None
    version = response.get('configuration_preconditions')
    if type(version) is not int or version < 0:
        return None
    return version == 1


def supports_guarded_configuration(client, capability: str) -> bool:
    """Require the base executor contract and an explicit version for the requested guard."""
    try:
        response = json.loads(client.command('/layout_executor_capabilities'),
                              object_pairs_hook=_unique_object, parse_constant=_reject_constant)
        return (isinstance(response, dict)
                and type(response.get(capability)) is int
                and response[capability] == 1
                and type(response.get('configuration_preconditions')) is int
                and response['configuration_preconditions'] == 1)
    except Exception:
        return False


def supports_unconfigured_recipe_preconditions(client) -> bool:
    return supports_guarded_configuration(client, 'unconfigured_recipe_preconditions')


def mall_configuration_guard(unit, recipe, gate, circuit_enabled, requester_position, requester_unit, groups):
    """Encode the observed assembler and requester identities for the executor."""
    return {'unit_number': unit, 'recipe': recipe, 'logistic_condition': gate,
            'circuit_enabled': circuit_enabled,
            'requester': {'entity': 'requester-chest', 'position': dict(zip(('x', 'y'), requester_position)),
                          'unit_number': requester_unit, 'groups': groups}}
