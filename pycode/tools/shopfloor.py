"""Shopfloor API helpers for reporting CON readiness."""

from __future__ import annotations

import base64
import json
import os
import re
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from contextlib import contextmanager
from datetime import date
from pathlib import Path

from manufacturing.state_store import atomic_write_json, locked_state_file

SHOPFLOOR_BASE_URL = os.getenv("SHOPFLOOR_BASE_URL", "https://app01.internal.divian.hu:9000").rstrip("/")
SHOPFLOOR_USERNAME = os.getenv("SHOPFLOOR_USERNAME", "alkatresz")
SHOPFLOOR_PASSWORD = os.getenv("SHOPFLOOR_PASSWORD", "PPddaa1234")
SHOPFLOOR_CHECKPOINT_ID = int(os.getenv("SHOPFLOOR_CHECKPOINT_ID", "103"))
SHOPFLOOR_TAB_ID = int(os.getenv("SHOPFLOOR_TAB_ID", "178"))
SHOPFLOOR_ASSEMBLY_CHECKPOINT_ID = int(os.getenv("SHOPFLOOR_ASSEMBLY_CHECKPOINT_ID", "104"))
SHOPFLOOR_ASSEMBLY_TAB_ID = int(os.getenv("SHOPFLOOR_ASSEMBLY_TAB_ID", "181"))
SHOPFLOOR_FRONT_CHECKPOINT_ID = int(os.getenv("SHOPFLOOR_FRONT_CHECKPOINT_ID", "107"))
SHOPFLOOR_FRONT_TAB_ID = int(os.getenv("SHOPFLOOR_FRONT_TAB_ID", "182"))
SHOPFLOOR_PART_WORKSTATION_CHECKPOINT_ID = int(os.getenv("SHOPFLOOR_PART_WORKSTATION_CHECKPOINT_ID", "140"))
SHOPFLOOR_PART_WORKSTATION_TAB_ID = int(os.getenv("SHOPFLOOR_PART_WORKSTATION_TAB_ID", "237"))
TOPFLOOR_USERNAME = os.getenv("TOPFLOOR_USERNAME", "elzaras")
TOPFLOOR_PASSWORD = os.getenv("TOPFLOOR_PASSWORD", "PPddaa1234")
TOPFLOOR_BOXING_CHECKPOINT_ID = int(os.getenv("TOPFLOOR_BOXING_CHECKPOINT_ID", "124"))
TOPFLOOR_BOXING_TAB_ID = int(os.getenv("TOPFLOOR_BOXING_TAB_ID", "202"))
TOPFLOOR_UNLOADING_CHECKPOINT_ID = int(os.getenv("TOPFLOOR_UNLOADING_CHECKPOINT_ID", "126"))
TOPFLOOR_UNLOADING_TAB_ID = int(os.getenv("TOPFLOOR_UNLOADING_TAB_ID", "204"))
TOPFLOOR_STORAGE_CHECKPOINT_ID = int(os.getenv("TOPFLOOR_STORAGE_CHECKPOINT_ID", "137"))
TOPFLOOR_STORAGE_TAB_ID = int(os.getenv("TOPFLOOR_STORAGE_TAB_ID", "228"))
TOPFLOOR_TRANSFER_CHECKPOINT_ID = int(os.getenv("TOPFLOOR_TRANSFER_CHECKPOINT_ID", "136"))
TOPFLOOR_TRANSFER_TAB_ID = int(os.getenv("TOPFLOOR_TRANSFER_TAB_ID", "223"))
TOPFLOOR_BOX_CTS_ID = int(os.getenv("TOPFLOOR_BOX_CTS_ID", "24"))
TOPFLOOR_RUNTIME_DIR = Path(os.getenv("TOPFLOOR_RUNTIME_DIR", "runtime/gyartasi-papirok/topfloor"))
SHOPFLOOR_MAX_CONCURRENT_REQUESTS = max(1, int(os.getenv("SHOPFLOOR_MAX_CONCURRENT_REQUESTS", "3")))
SHOPFLOOR_PROCESS_PAYLOAD = {
    "allowAnonymousInventory": False,
    "cdsmId": 4,
    "coPromptForScanQty": False,
    "coSequence": 2,
    "conId": 0,
    "contId": 2,
    "contextId": 1,
    "cptSubAltOperations": True,
    "doLoadConfirm": False,
    "doPromptForScanQty": False,
    "enableWorkOrderOperations": True,
    "isAnonymousInventory": None,
    "isDuplicateScan": False,
    "lcId": None,
    "manualIssueXml": None,
    "needsConfirmation": True,
    "oprId": 153,
    "oprIdAlt": 0,
    "oprIdSub": 0,
    "sttId": 3003,
    "validateData": None,
}

_SHOPFLOOR_REQUEST_SEMAPHORE = threading.BoundedSemaphore(SHOPFLOOR_MAX_CONCURRENT_REQUESTS)


def _shopfloor_log_timing(label: str, elapsed_seconds: float, *, status: int | str = "") -> None:
    """Write one console timing line for Insight/Shopfloor debugging."""
    status_text = f" status={status}" if status != "" else ""
    print(f"[shopfloor] {label}{status_text} took {elapsed_seconds:.3f}s", flush=True)


@contextmanager
def _shopfloor_request_slot():
    """Bound concurrent Insight/Shopfloor requests so user bursts stay controlled."""
    _SHOPFLOOR_REQUEST_SEMAPHORE.acquire()
    try:
        yield
    finally:
        _SHOPFLOOR_REQUEST_SEMAPHORE.release()


class ShopfloorApiClient:
    """Small authenticated Shopfloor API client for multi-step workflows."""

    def __init__(self, auth_header: str, connection_id: str, *, base_url: str | None = None):
        self.auth_header = auth_header
        self.connection_id = connection_id
        self.quoted_connection_id = urllib.parse.quote(connection_id, safe="")
        self.base_url = (base_url or SHOPFLOOR_BASE_URL).rstrip("/")
        self.context = ssl._create_unverified_context()

    @classmethod
    def for_endpoint(cls, ready_endpoint: str, *, base_url: str | None = None) -> "ShopfloorApiClient":
        """Create an API client with the credentials for an endpoint family."""
        auth_header = _shopfloor_auth_header(*_shopfloor_ready_endpoint_credentials(ready_endpoint))
        if base_url is None:
            return cls(auth_header, _shopfloor_negotiate_connection_id(auth_header))
        return cls(auth_header, _shopfloor_negotiate_connection_id(auth_header, base_url=base_url), base_url=base_url)

    def post_json_url(
        self,
        url: str,
        payload: object | None = None,
        *,
        timeout: int = 20,
        timing_label: str = "post-json",
    ) -> tuple[int, str]:
        """POST JSON to a Shopfloor URL and return status and body."""
        data = json.dumps({} if payload is None else payload, ensure_ascii=False).encode("utf-8")
        return self._request(url, "POST", data, timeout=timeout, timing_label=timing_label)

    def get_json(self, path: str, query: dict, *, timing_label: str) -> tuple[int, str]:
        """Read a JSON resource from this client's Shopfloor server."""
        url = f"{self.base_url}/{path.lstrip('/')}?{urllib.parse.urlencode(query)}"
        return self._request(url, "GET", None, timeout=20, timing_label=timing_label)

    def _request(self, url: str, method: str, data: bytes | None, *, timeout: int, timing_label: str) -> tuple[int, str]:
        headers = {"Authorization": self.auth_header, "Content-Type": "application/json"}
        req = urllib.request.Request(url, method=method, data=data, headers=headers)
        started_at = time.perf_counter()
        try:
            with _shopfloor_request_slot():
                with urllib.request.urlopen(req, context=self.context, timeout=timeout) as response:
                    body = response.read().decode("utf-8", errors="ignore")
                    status_code = int(response.getcode() or 0)
                    _shopfloor_log_timing(timing_label, time.perf_counter() - started_at, status=status_code)
                    return status_code, body
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="ignore")
            status_code = int(exc.code or 0)
            _shopfloor_log_timing(timing_label, time.perf_counter() - started_at, status=status_code)
            return status_code, body
        except Exception:
            _shopfloor_log_timing(timing_label, time.perf_counter() - started_at, status="error")
            raise

    def run_procedure(
        self,
        checkpoint_id: int,
        tab_id: int,
        procedure_id: int,
        payload: object | None = None,
        *,
        processing_options: int | None = None,
    ) -> tuple[int, str]:
        """Run a Shopfloor tab procedure."""
        query_parts: list[str] = []
        if processing_options is not None:
            query_parts.append(f"processingOptions={int(processing_options)}")
        query_parts.append(f"connectionId={self.quoted_connection_id}")
        query = "&".join(query_parts)
        url = (
            f"{self.base_url}/api/shopfloor/checkpoints/{int(checkpoint_id)}"
            f"/tabs/{int(tab_id)}/runprocedure/{int(procedure_id)}?{query}"
        )
        label = f"runprocedure cpt={int(checkpoint_id)} tab={int(tab_id)} proc={int(procedure_id)}"
        return self.post_json_url(url, payload, timing_label=label)

    def scan_endpoint(
        self,
        checkpoint_id: int,
        tab_id: int,
        endpoint_name: str,
        scan_text: str,
        payload: object,
    ) -> tuple[int, str]:
        """Submit a validatescan/processscan request."""
        quoted_scan = urllib.parse.quote(str(scan_text or "").strip(), safe="")
        url = (
            f"{self.base_url}/api/shopfloor/checkpoints/{int(checkpoint_id)}"
            f"/tabs/{int(tab_id)}/{endpoint_name}/{quoted_scan}?connectionId={self.quoted_connection_id}"
        )
        label = f"{endpoint_name} cpt={int(checkpoint_id)} tab={int(tab_id)} scan={str(scan_text or '').strip()}"
        return self.post_json_url(url, payload, timing_label=label)


def extract_con_code(value: object) -> str:
    """Extract a normalized CON code from free text."""
    text = str(value or "").strip().upper()
    match = re.search(r"\bCON\D*?(\d{6,})\b", text)
    return f"CON{match.group(1)}" if match else ""


def report_con_ready(
    con_code: str,
    *,
    use_assembly_validate: bool = False,
    ready_endpoint: str = "default",
    client: ShopfloorApiClient | None = None,
) -> tuple[int, str, str]:
    """Report a CON as ready through the configured Shopfloor endpoint."""
    con_text = str(con_code or "").strip().upper()
    match = re.fullmatch(r"CON(\d{1,12})", con_text)
    if not match:
        raise ValueError(f"Érvénytelen CON azonosító: {con_code}")
    con_id = int(match.group(1))

    checkpoint_id, tab_id, requires_validate = _shopfloor_ready_endpoint_config(ready_endpoint, use_assembly_validate)
    client = client or ShopfloorApiClient.for_endpoint(ready_endpoint)
    request_body = _shopfloor_process_payload(con_id)

    if requires_validate:
        validate_status_code, validate_response_body = client.scan_endpoint(
            checkpoint_id,
            tab_id,
            "validatescan",
            con_text,
            json.loads(request_body.decode("utf-8")),
        )
        if not shopfloor_response_succeeded(validate_status_code, validate_response_body):
            return validate_status_code, validate_response_body, "validatescan"
        validate_data = _shopfloor_extract_validate_data(validate_response_body)
        process_body = _shopfloor_process_payload(con_id, validate_data)
        process_status_code, process_response_body = client.scan_endpoint(
            checkpoint_id,
            tab_id,
            "processscan",
            con_text,
            json.loads(process_body.decode("utf-8")),
        )
        return process_status_code, process_response_body, "processscan"

    status_code, response_body = client.scan_endpoint(
        checkpoint_id,
        tab_id,
        "processscan",
        con_text,
        json.loads(request_body.decode("utf-8")),
    )
    return status_code, response_body, "processscan"


def create_topfloor_box(con_description: str = "", client: ShopfloorApiClient | None = None) -> dict[str, object]:
    """Create a Topfloor box container and persist its draft metadata."""
    _topfloor_require_no_other_open_box("")
    client = client or ShopfloorApiClient.for_endpoint("topfloor_boxing")
    return _topfloor_create_box(client, con_description=con_description)


def create_closed_topfloor_category_box(
    category_key: str,
    *,
    con_description: str = "",
    created_by: str = "",
    client: ShopfloorApiClient | None = None,
) -> dict[str, object]:
    """Create, close, and assign a Topfloor box to a category."""
    _topfloor_require_no_other_open_box(category_key)
    client = client or ShopfloorApiClient.for_endpoint("topfloor_boxing")
    box = create_topfloor_box(con_description=con_description, client=client)
    closed = close_topfloor_box_with_items(box, (), con_description=con_description, client=client)
    closed = {**dict(closed), "createdBy": str(created_by or "").strip() or "Err404"}
    _save_topfloor_category_box(category_key, closed, open_state=False)
    return closed


def open_topfloor_box(box: dict[str, object] | int, client: ShopfloorApiClient | None = None) -> dict[str, object]:
    """Open an existing Topfloor box and refresh its state."""
    _topfloor_require_no_other_open_box("")
    client = client or ShopfloorApiClient.for_endpoint("topfloor_boxing")
    con_id = _topfloor_box_con_id(box)
    _topfloor_open_box(client, con_id)
    return {"conId": con_id, "opened": True}


def open_topfloor_category_box(
    category_key: str,
    *,
    con_description: str | None = None,
    client: ShopfloorApiClient | None = None,
) -> dict[str, object]:
    """Open the box assigned to a Topfloor category."""
    _topfloor_require_no_other_open_box(category_key)
    box = _topfloor_box_with_description(_topfloor_category_box(category_key), con_description)
    _save_topfloor_category_box(category_key, box, open_state=False)
    result = open_topfloor_box(box, client=client)
    _save_topfloor_category_box(category_key, box, open_state=True)
    return result


def unload_topfloor_item_into_box(
    box: dict[str, object] | int,
    barcode_id: str,
    client: ShopfloorApiClient | None = None,
) -> dict[str, object]:
    """Unload one item and add it to an already-open Topfloor box."""
    client = client or ShopfloorApiClient.for_endpoint("topfloor_boxing")
    con_id = _topfloor_box_con_id(box)
    scan = str(barcode_id or "").strip()
    if not scan:
        raise ValueError("Hiányzik a Topfloor tétel barcodeId.")
    scan_result = _topfloor_try_scan_unloading_item(client, scan)
    _topfloor_put_item_in_box(client, con_id, scan)
    _topfloor_update_box(client, con_id)
    return {"conId": con_id, "barcodeId": scan, "state": "loaded", "scan": scan_result}


def unload_topfloor_items_into_box(
    box: dict[str, object] | int,
    barcode_ids: list[str] | tuple[str, ...],
    client: ShopfloorApiClient | None = None,
) -> dict[str, object]:
    """Unload multiple items into an already-open Topfloor box."""
    client = client or ShopfloorApiClient.for_endpoint("topfloor_boxing")
    loaded_items: list[str] = []
    failed_items: list[dict[str, str]] = []
    for barcode_id in barcode_ids:
        clean_barcode_id = str(barcode_id or "").strip()
        if not clean_barcode_id:
            continue
        try:
            result = unload_topfloor_item_into_box(box, clean_barcode_id, client=client)
        except Exception as exc:
            failed_items.append({"barcodeId": clean_barcode_id, "error": str(exc)})
            continue
        loaded_items.append(str(result["barcodeId"]))
    return {"conId": _topfloor_box_con_id(box), "items": loaded_items, "failedItems": failed_items}


def close_topfloor_box_with_items(
    box: dict[str, object] | int,
    loaded_barcode_ids: list[str] | tuple[str, ...] = (),
    *,
    con_date: str = "",
    con_description: str | None = None,
    cts_id: int | None = None,
    client: ShopfloorApiClient | None = None,
) -> dict[str, object]:
    """Close a Topfloor box after its loaded items are known."""
    client = client or ShopfloorApiClient.for_endpoint("topfloor_boxing")
    box_payload = _topfloor_box_payload(box, con_date=con_date, con_description=con_description, cts_id=cts_id)
    _topfloor_close_box(
        client,
        int(box_payload["conId"]),
        str(box_payload["conDate"]),
        str(box_payload["conDescription"]),
        int(box_payload["ctsId"]),
    )
    completed_items = [str(item).strip() for item in loaded_barcode_ids if str(item).strip()]
    return {**box_payload, "items": completed_items, "closed": True}


def close_topfloor_category_box_with_items(
    category_key: str,
    loaded_barcode_ids: list[str] | tuple[str, ...],
    *,
    con_description: str | None = None,
    client: ShopfloorApiClient | None = None,
) -> dict[str, object]:
    """Close a Topfloor category box with loaded item IDs."""
    box = _topfloor_box_with_description(_topfloor_category_box(category_key), con_description)
    result = close_topfloor_box_with_items(box, loaded_barcode_ids, con_description=con_description, client=client)
    _save_topfloor_category_box(category_key, result, open_state=False)
    return result


def load_and_close_topfloor_category_box(
    category_key: str,
    barcode_ids: list[str] | tuple[str, ...],
    *,
    con_description: str | None = None,
    client: ShopfloorApiClient | None = None,
) -> dict[str, object]:
    """Load items into an open Topfloor category box and close it."""
    client = client or ShopfloorApiClient.for_endpoint("topfloor_boxing")
    box = _topfloor_box_with_description(_topfloor_category_box(category_key), con_description)
    _save_topfloor_category_box(category_key, box, open_state=True)
    loaded = unload_topfloor_items_into_box(box, barcode_ids, client=client)
    result = close_topfloor_category_box_with_items(
        category_key,
        loaded["items"],
        con_description=con_description,
        client=client,
    )
    return {**result, "failedItems": loaded.get("failedItems", [])}


def reprint_topfloor_category_label(
    category_key: str,
    *,
    con_description: str | None = None,
    client: ShopfloorApiClient | None = None,
) -> dict[str, object]:
    """Trigger Topfloor label reprint by opening and closing a completed box."""
    _topfloor_require_no_other_open_box(category_key)
    client = client or ShopfloorApiClient.for_endpoint("topfloor_boxing")
    box = _topfloor_box_with_description(_topfloor_category_box(category_key), con_description)
    _save_topfloor_category_box(category_key, box, open_state=False)
    open_topfloor_box(box, client=client)
    _save_topfloor_category_box(category_key, box, open_state=True)
    result = close_topfloor_box_with_items(box, (), con_description=con_description, client=client)
    _save_topfloor_category_box(category_key, result, open_state=False)
    return {**result, "reprinted": True}


def issue_topfloor_storage_box(
    category_key: str,
    *,
    box_type_name: str,
    box_type_code: str,
    box_type_id: int | None,
    client: ShopfloorApiClient | None = None,
) -> dict[str, object]:
    """Issue a physical storage box for a completed Topfloor category."""
    clean_name = str(box_type_name or "").strip()
    clean_code = str(box_type_code or "").strip()
    clean_id = int(box_type_id or 0)
    if not clean_name or clean_name == "Válassz dobozt!":
        raise ValueError("Válassz dobozt a kiadáshoz.")
    box = _topfloor_category_box(category_key)
    if clean_name != "Nincs":
        if not clean_code or clean_id <= 0:
            raise ValueError("Hiányzik a kiadandó doboz típusa.")
        client = client or ShopfloorApiClient.for_endpoint("topfloor_boxing")
        _topfloor_issue_storage_box(client, clean_code, clean_id)
    result = {
        **dict(box),
        "storageBoxIssued": True,
        "storageBoxName": clean_name,
        "storageBoxCode": clean_code,
        "storageBoxId": clean_id if clean_name != "Nincs" else None,
        "storageBoxIssuedAt": date.today().isoformat(),
    }
    _save_topfloor_category_box(category_key, result, open_state=bool(box.get("open")))
    return result


def transfer_hettich_inventory_item(
    *,
    itm_id: int | str,
    quantity: int | float | str,
    uom_code: str,
    item_number: str = "",
    client: ShopfloorApiClient | None = None,
) -> dict[str, object]:
    """Move one Hettich item from Anyag.anyag (8) to ÜZEMI Raktár.Üzem (10)."""
    clean_item_id = int(str(itm_id or "0").strip())
    clean_quantity_text = str(quantity or "").strip().replace(",", ".")
    clean_uom_code = str(uom_code or "").strip()
    if clean_item_id <= 0:
        raise ValueError("Hiányzik az átraktározandó tétel itmID értéke.")
    try:
        numeric_quantity = int(float(clean_quantity_text))
    except ValueError as exc:
        raise ValueError("Érvénytelen az átraktározandó mennyiség.") from exc
    if numeric_quantity <= 0:
        raise ValueError("Az átraktározandó mennyiségnek pozitívnak kell lennie.")
    transfer_quantity = numeric_quantity
    if not clean_uom_code:
        raise ValueError("Hiányzik az átraktározandó tétel PrimaryUOMCode értéke.")
    client = client or ShopfloorApiClient.for_endpoint("topfloor_transfer")
    payload = {
        "glcCode": "UNDEFINED",
        "invtComment": "",
        "invtTransDate": None,
        "invtTransUomQty": transfer_quantity,
        "invtTypeId": 6,
        "isLocQty": False,
        "itmId": clean_item_id,
        "lcIdFrom": 8,
        "lcIdTo": 10,
        "lotId": None,
        "prdId": None,
        "transUomCode": clean_uom_code,
    }
    status_code, response_body = client.run_procedure(
        TOPFLOOR_TRANSFER_CHECKPOINT_ID,
        TOPFLOOR_TRANSFER_TAB_ID,
        2,
        payload,
    )
    _shopfloor_require_success(
        status_code,
        response_body,
        f"Hettich átraktározás {str(item_number or clean_item_id).strip()}",
    )
    return {"itmId": clean_item_id, "quantity": transfer_quantity, "uomCode": clean_uom_code}


def _shopfloor_auth_header(username: str = SHOPFLOOR_USERNAME, password: str = SHOPFLOOR_PASSWORD) -> str:
    """Return the Basic auth header for Shopfloor API calls."""
    auth_raw = f"{username}:{password}"
    auth_b64 = base64.b64encode(auth_raw.encode("utf-8", errors="ignore")).decode("ascii", errors="ignore")
    return f"Basic {auth_b64}"


def _shopfloor_negotiate_connection_id(auth_header: str, *, base_url: str | None = None) -> str:
    """Open a SignalR-style Shopfloor session and return its connection id."""
    encoded_auth = urllib.parse.quote(auth_header, safe="")
    server = (base_url or SHOPFLOOR_BASE_URL).rstrip("/")
    negotiate_url = f"{server}/api/hubs/mainhub/negotiate?authorize={encoded_auth}&negotiateVersion=1"
    req = urllib.request.Request(negotiate_url, method="POST")
    context = ssl._create_unverified_context()
    started_at = time.perf_counter()
    try:
        with _shopfloor_request_slot():
            with urllib.request.urlopen(req, context=context, timeout=15) as response:
                body = response.read().decode("utf-8", errors="ignore")
                _shopfloor_log_timing("negotiate connectionId", time.perf_counter() - started_at, status=int(response.getcode() or 0))
                payload = json.loads(body or "{}")
    except Exception:
        _shopfloor_log_timing("negotiate connectionId", time.perf_counter() - started_at, status="error")
        raise
    connection_id = str(payload.get("connectionId", "")).strip()
    if not connection_id:
        raise RuntimeError("A shopfloor negotiate válaszban nincs connectionId.")
    return connection_id


def _shopfloor_process_payload(con_id: int, validate_data: object | None = None) -> bytes:
    """Build the JSON processscan body for a CON id."""
    payload = dict(SHOPFLOOR_PROCESS_PAYLOAD)
    payload["conId"] = con_id
    if validate_data is not None:
        payload["validateData"] = validate_data
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")


def _shopfloor_extract_validate_data(response_body: str) -> object | None:
    """Extract validateData from a validatescan response body."""
    try:
        payload = json.loads(response_body or "null")
    except json.JSONDecodeError:
        return None
    if payload is None:
        return None
    if isinstance(payload, dict):
        for key in ("validateData", "data", "result"):
            value = payload.get(key)
            if value is not None:
                return value
    return payload


def shopfloor_response_error(response_body: str) -> str:
    """Return an application-level Shopfloor error reported in a JSON body.

    Shopfloor can return HTTP 200 while the body contains a severity-16
    message. Those responses must not be treated as successful scans.
    """
    try:
        payload = json.loads(response_body or "null")
    except json.JSONDecodeError:
        return ""

    def find_error(value: object) -> str:
        if isinstance(value, dict):
            try:
                severity = int(value.get("severity", 0) or 0)
            except (TypeError, ValueError):
                severity = 0
            if severity >= 16:
                message = value.get("message", "")
                if isinstance(message, dict):
                    nested_message = find_error(message)
                    if nested_message:
                        return nested_message
                clean_message = str(message or "").strip()
                number = str(value.get("number", "") or "").strip()
                suffix = f" (severity {severity}{', number ' + number if number else ''})"
                return f"{clean_message}{suffix}" if clean_message else suffix.strip()
            for nested in value.values():
                error = find_error(nested)
                if error:
                    return error
        elif isinstance(value, list):
            for nested in value:
                error = find_error(nested)
                if error:
                    return error
        return ""

    return find_error(payload)


def shopfloor_response_succeeded(status_code: int, response_body: str) -> bool:
    """Return whether both HTTP and Shopfloor application status succeeded."""
    return 200 <= int(status_code) < 300 and not shopfloor_response_error(response_body)


def _topfloor_create_box(client: ShopfloorApiClient, *, con_description: str = "") -> dict[str, object]:
    """Run the Topfloor create/update sequence for a new box."""
    _topfloor_require_no_other_open_box("")
    status_code, response_body = client.run_procedure(
        TOPFLOOR_BOXING_CHECKPOINT_ID,
        TOPFLOOR_BOXING_TAB_ID,
        1,
        processing_options=2,
    )
    _shopfloor_require_success(status_code, response_body, "topfloor create box")
    data = _topfloor_response_data(response_body)
    con_id = int(data.get("conId") or 0)
    cts_id = int(data.get("ctsId") or TOPFLOOR_BOX_CTS_ID)
    if con_id <= 0:
        raise RuntimeError("A Topfloor doboz létrehozási válaszban nincs conId.")
    con_date = date.today().isoformat()
    # TODO: Generate the final Topfloor box description.
    con_desc = str(con_description or "")
    _topfloor_update_box(client, con_id)
    return {
        "conId": con_id,
        "conDate": con_date,
        "conDescription": con_desc,
        "ctsId": cts_id,
        "raw": data,
    }


def _topfloor_open_box(client: ShopfloorApiClient, con_id: int) -> None:
    """Open an existing Topfloor box before item scans."""
    _topfloor_require_no_other_open_box("")
    status_code, response_body = client.run_procedure(
        TOPFLOOR_BOXING_CHECKPOINT_ID,
        TOPFLOOR_BOXING_TAB_ID,
        2,
        {"scan": f"CON{int(con_id)}"},
    )
    _shopfloor_require_success(status_code, response_body, "topfloor open box")
    _topfloor_update_box(client, con_id)


def _topfloor_update_box(client: ShopfloorApiClient, con_id: int) -> None:
    """Refresh Topfloor box state after open/create/item insert."""
    status_code, response_body = client.run_procedure(
        TOPFLOOR_BOXING_CHECKPOINT_ID,
        TOPFLOOR_BOXING_TAB_ID,
        3,
        {"conId": int(con_id)},
    )
    _shopfloor_require_success(status_code, response_body, "topfloor update box")


def _topfloor_put_item_in_box(client: ShopfloorApiClient, con_id: int, barcode_id: str) -> None:
    """Put one unloaded item into an open Topfloor box."""
    status_code, response_body = client.run_procedure(
        TOPFLOOR_BOXING_CHECKPOINT_ID,
        TOPFLOOR_BOXING_TAB_ID,
        4,
        {
            "conId": int(con_id),
            "scan": str(barcode_id),
            "cptId": TOPFLOOR_BOXING_CHECKPOINT_ID,
        },
        processing_options=2,
    )
    _shopfloor_require_success(status_code, response_body, f"topfloor put item {barcode_id}")


def _topfloor_close_box(
    client: ShopfloorApiClient,
    con_id: int,
    con_date: str,
    con_description: str,
    cts_id: int,
) -> None:
    """Close/save a Topfloor box."""
    status_code, response_body = client.run_procedure(
        TOPFLOOR_BOXING_CHECKPOINT_ID,
        TOPFLOOR_BOXING_TAB_ID,
        5,
        {
            "conId": int(con_id),
            "conDate": str(con_date),
            "conDescription": str(con_description),
            "ctsId": int(cts_id),
        },
        processing_options=2,
    )
    _shopfloor_require_success(status_code, response_body, "topfloor close box")


def _topfloor_issue_storage_box(client: ShopfloorApiClient, box_code: str, box_id: int) -> None:
    """Issue one physical box from inventory for Topfloor packing."""
    status_code, response_body = client.run_procedure(
        TOPFLOOR_STORAGE_CHECKPOINT_ID,
        TOPFLOOR_STORAGE_TAB_ID,
        1,
        {
            "scan": str(box_code),
            "invtTypeId": 3,
            "uomPriority": 0,
        },
    )
    _shopfloor_require_success(status_code, response_body, f"topfloor storage box scan {box_code}")
    status_code, response_body = client.run_procedure(
        TOPFLOOR_STORAGE_CHECKPOINT_ID,
        TOPFLOOR_STORAGE_TAB_ID,
        2,
        {
            "itmId": int(box_id),
            "lotId": None,
            "invtTypeId": 3,
            "invtTransDate": date.today().isoformat(),
            "prdId": None,
            "invtTransUomQty": 1,
            "transUomCode": "DB   ",
            "glcCode": "UNDEFINED",
            "invtComment": "",
            "lcIdFrom": 8,
            "lcIdTo": None,
            "isLocQty": False,
        },
    )
    _shopfloor_require_success(status_code, response_body, f"topfloor storage box issue {box_code}")


def _topfloor_scan_unloading_item(client: ShopfloorApiClient, barcode_id: str) -> None:
    """Scan one item through the Topfloor unloading validatescan/processscan flow."""
    con_id = _shopfloor_scan_numeric_id(barcode_id)
    scan_text = _shopfloor_scan_text(barcode_id)
    validate_body = _shopfloor_process_payload(con_id)
    status_code, response_body = client.scan_endpoint(
        TOPFLOOR_UNLOADING_CHECKPOINT_ID,
        TOPFLOOR_UNLOADING_TAB_ID,
        "validatescan",
        scan_text,
        json.loads(validate_body.decode("utf-8")),
    )
    _shopfloor_require_success(status_code, response_body, f"topfloor unloading validatescan {barcode_id}")
    validate_data = _shopfloor_extract_validate_data(response_body)
    process_body = _shopfloor_process_payload(con_id, validate_data)
    status_code, response_body = client.scan_endpoint(
        TOPFLOOR_UNLOADING_CHECKPOINT_ID,
        TOPFLOOR_UNLOADING_TAB_ID,
        "processscan",
        scan_text,
        json.loads(process_body.decode("utf-8")),
    )
    _shopfloor_require_success(status_code, response_body, f"topfloor unloading processscan {barcode_id}")


def _topfloor_try_scan_unloading_item(client: ShopfloorApiClient, barcode_id: str) -> dict[str, object]:
    """Best-effort unloading scan before adding an item to a Topfloor box."""
    try:
        _topfloor_scan_unloading_item(client, barcode_id)
    except Exception as exc:
        return {
            "ok": False,
            "skipped": True,
            "error": str(exc),
        }
    return {
        "ok": True,
        "skipped": False,
        "error": "",
    }


def _topfloor_response_data(response_body: str) -> dict[str, object]:
    """Extract the nested Topfloor procedure data object."""
    try:
        payload = json.loads(response_body or "{}")
    except json.JSONDecodeError as exc:
        raise RuntimeError("A Topfloor válasz nem érvényes JSON.") from exc
    parameters = payload.get("parameters") if isinstance(payload, dict) else None
    data = parameters.get("data") if isinstance(parameters, dict) else None
    if not isinstance(data, dict):
        raise RuntimeError("A Topfloor válaszban nincs parameters.data objektum.")
    return data


def _topfloor_box_con_id(box: dict[str, object] | int) -> int:
    """Extract a numeric box CON ID from a box payload."""
    if isinstance(box, dict):
        con_id = int(box.get("conId") or 0)
    else:
        con_id = int(box or 0)
    if con_id <= 0:
        raise ValueError("Hiányzik a Topfloor doboz conId.")
    return con_id


def _topfloor_box_payload(
    box: dict[str, object] | int,
    *,
    con_date: str = "",
    con_description: str | None = None,
    cts_id: int | None = None,
) -> dict[str, object]:
    """Build the closing payload fields for a Topfloor box."""
    source = box if isinstance(box, dict) else {}
    return {
        "conId": _topfloor_box_con_id(box),
        "conDate": str(con_date or source.get("conDate") or date.today().isoformat()),
        "conDescription": str((source.get("conDescription") or "") if con_description is None else con_description),
        "ctsId": int(cts_id or source.get("ctsId") or TOPFLOOR_BOX_CTS_ID),
    }


def _topfloor_box_with_description(box: dict[str, object], con_description: str | None) -> dict[str, object]:
    """Return a box payload with the submitted description applied."""
    if con_description is None:
        return dict(box)
    return {**dict(box), "conDescription": str(con_description)}


def _shopfloor_scan_numeric_id(value: object) -> int:
    """Extract the numeric ID needed by the Shopfloor scan payload."""
    text = str(value or "").strip().upper()
    match = re.search(r"\bCON\D*?(\d{1,12})\b", text) or re.search(r"\b(\d{1,12})\b", text)
    if not match:
        raise ValueError(f"Érvénytelen Shopfloor scan azonosító: {value}")
    return int(match.group(1))


def _shopfloor_scan_text(value: object) -> str:
    """Return the scan text used in the URL path."""
    text = str(value or "").strip().upper()
    if not text:
        raise ValueError("Hiányzik a Shopfloor scan azonosító.")
    if text.startswith("CON"):
        return extract_con_code(text) or text
    return text


def _shopfloor_require_success(status_code: int, response_body: str, action: str) -> None:
    """Raise when a Shopfloor step returns a non-success response."""
    application_error = shopfloor_response_error(response_body)
    if 200 <= int(status_code) < 300 and not application_error:
        return
    error = application_error or str(response_body or "").strip()[:300]
    raise RuntimeError(f"{action} sikertelen ({int(status_code)}): {error}")


def _topfloor_category_shipment_id(category_key: str) -> str:
    """Return the shipment ID encoded in a Topfloor category key."""
    shipment_id = str(category_key or "").split("::", 1)[0].strip()
    if not shipment_id:
        raise ValueError("Hiányzik a Topfloor shipmentID.")
    return shipment_id


def _topfloor_legacy_category_key(category_key: str) -> str:
    """Return the pre-buyerID Topfloor category key when applicable."""
    parts = str(category_key or "").split("::")
    if len(parts) >= 4:
        return "::".join(parts[:3])
    return str(category_key or "").strip()


def _topfloor_state_path(shipment_id: str) -> Path:
    """Return the Topfloor shipment state path."""
    clean_id = _topfloor_category_shipment_id(shipment_id)
    target_dir = TOPFLOOR_RUNTIME_DIR / clean_id
    target_dir.mkdir(parents=True, exist_ok=True)
    return target_dir / "state.json"


def _load_topfloor_state_payload(shipment_id: str) -> dict:
    """Load the raw Topfloor shipment state payload."""
    path = _topfloor_state_path(shipment_id)
    with locked_state_file():
        if not path.exists():
            return {}
        try:
            payload = json.loads(path.read_text(encoding="utf-8") or "{}")
        except Exception as exc:
            raise ValueError(f"A Topfloor állapotfájl nem olvasható: {path}") from exc
    if not isinstance(payload, dict):
        raise ValueError(f"A Topfloor állapotfájl tartalma érvénytelen: {path}")
    return payload


def _save_topfloor_state_payload(shipment_id: str, payload: dict) -> None:
    """Save the raw Topfloor shipment state payload."""
    path = _topfloor_state_path(shipment_id)
    with locked_state_file():
        atomic_write_json(path, payload)


def _load_topfloor_state_boxes(shipment_id: str) -> dict[str, dict]:
    """Load box assignments from one Topfloor shipment state file."""
    payload = _load_topfloor_state_payload(shipment_id)
    return {
        str(key): value
        for key, value in payload.items()
        if isinstance(value, dict) and str(key).startswith(f"{shipment_id}::")
    }


def _save_topfloor_state_box(category_key: str, box: dict[str, object]) -> None:
    """Save one Topfloor category box into its shipment state file."""
    shipment_id = _topfloor_category_shipment_id(category_key)
    with locked_state_file():
        payload = _load_topfloor_state_payload(shipment_id)
        clean_key = str(category_key).strip()
        legacy_key = _topfloor_legacy_category_key(clean_key)
        payload[clean_key] = dict(box)
        if legacy_key and legacy_key != clean_key:
            payload.pop(legacy_key, None)
        _save_topfloor_state_payload(shipment_id, payload)


def _load_topfloor_categories() -> dict[str, dict]:
    """Load Topfloor category-to-box assignments."""
    started_at = time.perf_counter()
    result: dict[str, dict] = {}
    for state_path in sorted(TOPFLOOR_RUNTIME_DIR.glob("*/state.json")):
        shipment_id = state_path.parent.name
        result.update(_load_topfloor_state_boxes(shipment_id))
    print(
        f"[topfloor-state] load categories count={len(result)} took {time.perf_counter() - started_at:.3f}s",
        flush=True,
    )
    return result


def _save_topfloor_category_box(category_key: str, box: dict[str, object], *, open_state: bool) -> None:
    """Save one Topfloor category assignment."""
    started_at = time.perf_counter()
    clean_key = str(category_key or "").strip()
    if not clean_key:
        raise ValueError("Hiányzik a Topfloor kategória azonosító.")
    box_payload = _topfloor_box_payload(box)
    categories = _load_topfloor_categories()
    existing = categories.get(clean_key) or categories.get(_topfloor_legacy_category_key(clean_key)) or {}
    extra_payload = {
        str(key): value
        for key, value in {**dict(existing), **dict(box)}.items()
        if str(key) not in {"conId", "conDate", "conDescription", "ctsId", "open", "closed"}
    }
    _save_topfloor_state_box(clean_key, {
        **extra_payload,
        "conId": int(box_payload["conId"]),
        "conDate": str(box_payload["conDate"]),
        "conDescription": str(box_payload["conDescription"]),
        "ctsId": int(box_payload["ctsId"]),
        "open": bool(open_state),
    })
    print(
        f"[topfloor-state] save category={clean_key} open={bool(open_state)} took {time.perf_counter() - started_at:.3f}s",
        flush=True,
    )


def _topfloor_category_box(category_key: str) -> dict[str, object]:
    """Return the assigned Topfloor box for a category."""
    clean_key = str(category_key or "").strip()
    payload = _load_topfloor_categories()
    box = payload.get(clean_key) or payload.get(_topfloor_legacy_category_key(clean_key))
    if not isinstance(box, dict) or not box.get("conId"):
        raise ValueError("Ehhez a Topfloor kategóriához nincs mentett doboz.")
    return box


def _topfloor_require_no_other_open_box(category_key: str) -> None:
    """Prevent opening multiple Topfloor boxes at the same time."""
    for open_key, box in _load_topfloor_categories().items():
        if not bool(box.get("open")):
            continue
        shipment_id = _topfloor_category_shipment_id(open_key)
        con_id = str(box.get("conId", "") or "").strip()
        description = str(box.get("conDescription", "") or "").strip()
        details = f"Szállítmány {shipment_id}, {con_id} ({open_key})" if con_id else f"Szállítmány {shipment_id}, {open_key}"
        if description:
            details = f"{details} - {description}"
        raise RuntimeError(f"Már nyitva van egy Anyagraktár doboz: {details}. Zárd le ezt, mielőtt másikat nyitsz.")


def _shopfloor_ready_endpoint_config(ready_endpoint: str, use_assembly_validate: bool) -> tuple[int, int, bool]:
    """Return checkpoint, tab, and validation mode for a ready endpoint key."""
    endpoint_key = str(ready_endpoint or "").strip().lower()
    if use_assembly_validate or endpoint_key == "assembly":
        return SHOPFLOOR_ASSEMBLY_CHECKPOINT_ID, SHOPFLOOR_ASSEMBLY_TAB_ID, True
    if endpoint_key == "front":
        return SHOPFLOOR_FRONT_CHECKPOINT_ID, SHOPFLOOR_FRONT_TAB_ID, True
    if endpoint_key in {"topfloor_boxing", "topfloor-boxing", "boxing"}:
        return TOPFLOOR_BOXING_CHECKPOINT_ID, TOPFLOOR_BOXING_TAB_ID, False
    if endpoint_key in {"topfloor_unloading", "topfloor-unloading", "unloading"}:
        return TOPFLOOR_UNLOADING_CHECKPOINT_ID, TOPFLOOR_UNLOADING_TAB_ID, True
    return SHOPFLOOR_CHECKPOINT_ID, SHOPFLOOR_TAB_ID, False


def _shopfloor_ready_endpoint_credentials(ready_endpoint: str) -> tuple[str, str]:
    """Return the internal Divian credentials for a ready endpoint."""
    endpoint_key = str(ready_endpoint or "").strip().lower()
    if endpoint_key == "part_workstation":
        return "alkatresz", SHOPFLOOR_PASSWORD
    if endpoint_key == "recut":
        return os.getenv("SHOPFLOOR_RECUT_USERNAME", SHOPFLOOR_USERNAME), os.getenv("SHOPFLOOR_RECUT_PASSWORD", SHOPFLOOR_PASSWORD)
    if endpoint_key in {
        "topfloor_boxing",
        "topfloor-boxing",
        "boxing",
        "topfloor_unloading",
        "topfloor-unloading",
        "unloading",
        "topfloor_transfer",
        "topfloor-transfer",
        "transfer",
    }:
        return TOPFLOOR_USERNAME, TOPFLOOR_PASSWORD
    return SHOPFLOOR_USERNAME, SHOPFLOOR_PASSWORD

