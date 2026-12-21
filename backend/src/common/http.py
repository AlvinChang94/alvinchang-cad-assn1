"""HTTP helpers shared by the API Lambda functions (API Gateway HTTP API, payload v2)."""
import base64
import json
import logging
from decimal import Decimal

logger = logging.getLogger()
logger.setLevel(logging.INFO)


class ApiError(Exception):
    """Raised by handlers to return a clean JSON error instead of a 500."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def _default(value):
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, set):
        return sorted(value)
    raise TypeError(f"Not serialisable: {type(value)}")


def respond(status: int, body, cache_seconds: int = 0) -> dict:
    headers = {"Content-Type": "application/json"}
    headers["Cache-Control"] = f"public, max-age={cache_seconds}" if cache_seconds else "no-store"
    return {"statusCode": status, "headers": headers, "body": json.dumps(body, default=_default)}


def error(err: ApiError) -> dict:
    return respond(err.status, {"error": err.code, "message": err.message})


def body_json(event) -> dict:
    raw = event.get("body") or "{}"
    if event.get("isBase64Encoded"):
        raw = base64.b64decode(raw).decode("utf-8")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ApiError(400, "BAD_JSON", "Request body must be valid JSON.") from exc
    if not isinstance(data, dict):
        raise ApiError(400, "BAD_JSON", "Request body must be a JSON object.")
    return data


def route_key(event) -> str:
    return event.get("routeKey", "")


def handle(router):
    """Decorator: dispatch on routeKey, turn ApiError into JSON, never leak stack traces."""

    def lambda_handler(event, context):
        key = route_key(event)
        fn = router.get(key)
        request_id = event.get("requestContext", {}).get("requestId")
        try:
            if fn is None:
                raise ApiError(404, "NO_ROUTE", f"No handler for {key}")
            result = fn(event)
            logger.info("request", extra={"route": key, "status": result["statusCode"], "apiRequestId": request_id})
            return result
        except ApiError as exc:
            logger.info("request", extra={"route": key, "status": exc.status, "error": exc.code, "apiRequestId": request_id})
            return error(exc)
        except Exception:  # noqa: BLE001 - log the trace, return a generic message
            logger.exception("unhandled", extra={"route": key, "apiRequestId": request_id})
            return error(ApiError(500, "INTERNAL", "Something went wrong. Please try again."))

    return lambda_handler
