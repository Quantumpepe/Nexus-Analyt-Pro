# Review-only lifecycle recovery patch; not automatically applied.
# Baseline commit: 9bc82ba164323ce04dd9ce40b9f83812e354d0a0
# Run from the repository root only after reviewing the changes.
# Default is check-only; --apply is explicit. No app imports or network calls.
import argparse
import ast
from pathlib import Path

CHANGES = [
  [
    "                \"WHERE status IN ('RESERVED','SUBMITTING') AND expires_ts<=? \"\r\n                \"AND (tx_hash IS NULL OR tx_hash='' OR tx_hash='0x')\",",
    "                \"WHERE status IN ('RESERVED','SUBMITTING') AND expires_ts<=? \"\r\n                \"AND (op_type NOT IN ('START_CLOSING','FINALIZE') OR (status='RESERVED' \"\r\n                \"AND COALESCE(privy_idempotency_key,'')='' AND COALESCE(request_body_hash,'')='')) \"\r\n                \"AND (tx_hash IS NULL OR tx_hash='' OR tx_hash='0x')\","
  ],
  [
    "                if st in {\"FAILED\", \"ABORTED\"}:\r\n                    retry_op_id = str(existing[\"operation_id\"] or \"\").strip()",
    "                if st in {\"FAILED\", \"ABORTED\"}:\r\n                    retry_op_id = str(existing[\"operation_id\"] or \"\").strip()\r\n                    if biz[0] in {\"START_CLOSING\", \"FINALIZE\"} and (existing[\"privy_idempotency_key\"] or existing[\"tx_hash\"]) and not str(existing[\"error_text\"] or \"\").startswith(\"lifecycle_receipt_reverted:\"):\r\n                        conn.execute(\"UPDATE nexus_live_operations SET status='RECOVERING', updated_ts=?, completed_ts=NULL WHERE operation_id=?\", (nowi, retry_op_id))\r\n                        conn.commit()\r\n                        return None"
  ],
  [
    "            cur = conn.execute(\r\n                f\"UPDATE nexus_live_operations SET {', '.join(sets)} WHERE {where}\",",
    "            if fields.get(\"expected_status\") is not None:\r\n                where += \" AND status=?\"\r\n                vals.append(str(fields[\"expected_status\"]).upper())\r\n            cur = conn.execute(\r\n                f\"UPDATE nexus_live_operations SET {', '.join(sets)} WHERE {where}\","
  ],
  [
    "                _live_op_update(close_op_id, \"SUBMITTING\", request_body_hash=body_hash, privy_idempotency_key=ref,\r\n                                expires_ts=int(time.time()) + 300)",
    "                if not _live_op_update(close_op_id, \"RECOVERING\", request_body_hash=body_hash, privy_idempotency_key=ref,\r\n                                       expires_ts=int(time.time()) + 300, expected_attempt=close_attempt, expected_status=\"RESERVED\"):\r\n                    raise RuntimeError(\"start_closing_reservation_lost\")"
  ],
  [
    "                _live_op_update(close_op_id, \"CONFIRMING\", tx_hash=close_tx, expires_ts=int(time.time()) + 180)\r\n                _privy_wait_receipt(close_tx, timeout_sec=45, chain_id=chain_id)\r\n                _live_op_update(close_op_id, \"SUCCEEDED\", tx_hash=close_tx)\r\n                status_id = 3\r\n            except Exception as close_exc:\r\n                try:\r\n                    _live_op_update(close_op_id, \"FAILED\", tx_hash=close_tx, error_text=str(close_exc)[:900])\r\n                except Exception:\r\n                    pass\r\n                raise",
    "                _live_op_update(close_op_id, \"RECOVERING\", tx_hash=close_tx, expires_ts=int(time.time()) + 180,\r\n                                expected_attempt=close_attempt, expected_status=\"RECOVERING\")\r\n                receipt = _privy_wait_receipt(close_tx, timeout_sec=45, chain_id=chain_id)\r\n                if not _lifecycle_receipt_matches(receipt, close_tx, 1):\r\n                    raise RuntimeError(\"start_closing_receipt_unverified\")\r\n                _live_op_update(close_op_id, \"SUCCEEDED\", tx_hash=close_tx,\r\n                                expected_attempt=close_attempt, expected_status=\"RECOVERING\")\r\n                status_id = 3\r\n            except Exception:\r\n                # Uncertain broadcasts stay RECOVERING, even without a hash.\r\n                raise"
  ],
  [
    "                _live_op_update(finalize_op_id, \"SUBMITTING\", request_body_hash=body_hash, privy_idempotency_key=ref,\r\n                                expires_ts=int(time.time()) + 300)",
    "                if not _live_op_update(finalize_op_id, \"RECOVERING\", request_body_hash=body_hash, privy_idempotency_key=ref,\r\n                                       expires_ts=int(time.time()) + 300, expected_attempt=finalize_attempt, expected_status=\"RESERVED\"):\r\n                    raise RuntimeError(\"finalize_reservation_lost\")"
  ],
  [
    "                _live_op_update(finalize_op_id, \"CONFIRMING\", tx_hash=finalize_tx, expires_ts=int(time.time()) + 180)\r\n                _privy_wait_receipt(finalize_tx, timeout_sec=90, chain_id=chain_id)\r\n                _live_op_update(finalize_op_id, \"SUCCEEDED\", tx_hash=finalize_tx)\r\n            except Exception as fin_exc:\r\n                try:\r\n                    _live_op_update(finalize_op_id, \"FAILED\", tx_hash=finalize_tx, error_text=str(fin_exc)[:900])\r\n                except Exception:\r\n                    pass\r\n                raise",
    "                _live_op_update(finalize_op_id, \"RECOVERING\", tx_hash=finalize_tx, expires_ts=int(time.time()) + 180,\r\n                                expected_attempt=finalize_attempt, expected_status=\"RECOVERING\")\r\n                receipt = _privy_wait_receipt(finalize_tx, timeout_sec=90, chain_id=chain_id)\r\n                if not _lifecycle_receipt_matches(receipt, finalize_tx, 1):\r\n                    raise RuntimeError(\"finalize_receipt_unverified\")\r\n                _live_op_update(finalize_op_id, \"SUCCEEDED\", tx_hash=finalize_tx,\r\n                                expected_attempt=finalize_attempt, expected_status=\"RECOVERING\")\r\n            except Exception:\r\n                # Preserve request identity until receipt verification.\r\n                raise"
  ],
  [
    "def _live_ops_reconcile_confirming(limit: int = 40) -> dict:",
    "def _lifecycle_receipt_matches(receipt, tx_hash, expected_status):\r\n    try:\r\n        txh = str(tx_hash or \"\").lower()\r\n        return (isinstance(receipt, dict) and re.fullmatch(r\"0x[0-9a-f]{64}\", txh) is not None\r\n                and str(receipt.get(\"transactionHash\") or \"\").lower() == txh\r\n                and receipt.get(\"status\") is not None\r\n                and int(str(receipt[\"status\"]), 16) == expected_status)\r\n    except (TypeError, ValueError):\r\n        return False\r\n\r\n\r\ndef _live_ops_reconcile_confirming(limit: int = 40) -> dict:"
  ],
  [
    "        if not receipt:\r\n            # ENGINE-401: a stored hash is not proof that the transaction was ever",
    "        if str(row.get(\"op_type\") or \"\").upper() in {\"START_CLOSING\", \"FINALIZE\"}:\r\n            if not (_lifecycle_receipt_matches(receipt, txh, 0) or _lifecycle_receipt_matches(receipt, txh, 1)):\r\n                out[\"pending\"] += 1\r\n                continue\r\n            succeeded = _lifecycle_receipt_matches(receipt, txh, 1)\r\n            try:\r\n                changed = _live_op_update(oid, \"SUCCEEDED\" if succeeded else \"FAILED\", tx_hash=txh,\r\n                    error_text=\"\" if succeeded else \"lifecycle_receipt_reverted:\" + txh,\r\n                    expected_attempt=int(row.get(\"attempt\") or 1), expected_status=row.get(\"status\"))\r\n                if changed:\r\n                    out[\"succeeded\" if succeeded else \"failed\"] += 1\r\n            except Exception:\r\n                out[\"errors\"].append(f\"{oid}:lifecycle_receipt_update_failed\")\r\n            continue\r\n        if not receipt:\r\n            # ENGINE-401: a stored hash is not proof that the transaction was ever"
  ]
]

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    path = Path('app.py')
    original = path.read_bytes().decode('utf-8')
    updated = original
    for old, new in CHANGES:
        if updated.count(old) != 1:
            raise SystemExit('Patch anchor missing or ambiguous: ' + repr(old[:100]))
        updated = updated.replace(old, new, 1)
    ast.parse(updated)
    if args.apply:
        path.write_bytes(updated.encode('utf-8'))
    print('Validated patch anchors and Python syntax; applied=' + str(args.apply))

if __name__ == '__main__':
    main()
