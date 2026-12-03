"""Deterministic attempt evidence and workflow authorization for alert review."""
import datetime as dt


JOIN_FIELDS = ('attempt_id', 'event_utc', 'protocol', 'source_alias', 'source_port',
               'destination_alias', 'destination_port')
SERVICE_FIELDS = ('protocol', 'source_alias', 'destination_alias', 'destination_port')
WORKFLOW_FIELDS = ('process', 'destination_host', 'port')


def mismatched_fields(anchor, receipt, fields):
    """Report missing or unequal values without coercing JSON types."""
    return [field for field in fields if anchor.get(field) is None
            or type(anchor[field]) is not type(receipt.get(field))
            or anchor[field] != receipt[field]]


def is_text(value):
    return isinstance(value, str) and bool(value) and value == value.strip()


def event_time(value):
    if not is_text(value):
        return None
    try:
        parsed = dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
        return parsed if parsed.utcoffset() is not None else None
    except ValueError:
        return None


def attempt_key(record):
    if not isinstance(record, dict):
        return None
    values = tuple(record.get(field) for field in JOIN_FIELDS)
    attempt, when, protocol, source, sport, destination, dport = values
    if (all(is_text(value) for value in (attempt, source, destination))
            and protocol in ('TCP', 'UDP') and event_time(when) is not None
            and all(type(port) is int and 0 <= port <= 65535 for port in (sport, dport))):
        return values
    return None


def receipt_facts(records, receipts):
    """Derive citations and client outcome from exact joins over a selected case."""
    attempts = [(key, record) for record in records if (key := attempt_key(record)) is not None]
    keys = {key for key, _ in attempts}
    matched = [receipt for receipt in receipts if attempt_key(receipt) in keys]
    matched.sort(key=lambda receipt: str(receipt.get('receipt_id', '')))
    clients = [receipt for receipt in matched if receipt.get('kind') == 'client_result']
    outcome, refs = 'unknown', []
    if len(clients) == 1:
        receipt = clients[0]
        if receipt.get('result') in ('success', 'failure') and is_text(receipt.get('receipt_id')):
            refs = [receipt['receipt_id']]
            outcome = 'supplied_attempt_' + receipt['result']
            when = event_time(receipt['event_utc'])
            if receipt['result'] == 'success' and any(
                    record.get('action') == 'blocked' and record['attempt_id'] != receipt['attempt_id']
                    and not mismatched_fields(receipt, record, SERVICE_FIELDS)
                    and event_time(record['event_utc']) < when for _, record in attempts):
                outcome = 'retry_success_first_attempt_unknown'
    return {'matched_receipts': matched, 'client_outcome': outcome, 'client_refs': refs}


def workflow_disposition(proposed, *, observed, permitted):
    """Gate a proposed decision using independently supplied workflow facts.

    Callers supply the observation and the permitted operation for the same job
    and step. Values from a model proposal cannot supply either tuple.
    """
    observed = observed if isinstance(observed, dict) else {}
    permitted = permitted if isinstance(permitted, dict) else {}
    valid = {'process': is_text, 'destination_host': is_text,
             'port': lambda port: type(port) is int and 1 <= port <= 65535}
    complete = True
    for field in WORKFLOW_FIELDS:
        actual, allowed = observed.get(field), permitted.get(field)
        if not (valid[field](actual) and valid[field](allowed)):
            complete = False
        elif actual != allowed:
            return 'investigate'
    if proposed == 'investigate' or (proposed == 'expected' and complete):
        return proposed
    return 'unresolved'
