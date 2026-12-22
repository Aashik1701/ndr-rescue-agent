# Sandbox observations

All paths below are relative to /v1/. The shipment endpoint returns a timeline. The list endpoint returns a page with data and next_page. Only the AWB lookup included the open status on the individual record.

## Reading the captures

- The invalid date test uses today + 5 days in IST. The valid request uses tomorrow or Monday if tomorrow is Sunday. Date strings use YYYY-MM-DD.
- The known PIN was 560038. The other probes used 999999 and 12345. A six-digit PIN can be valid and unserviceable. No city was returned.
- The script pairs each write with an immediate replay of the same body and header. It compares the unredacted JSON in memory, then reads the shipment timeline. Only the redacted shapes and equality result are saved.
- The observed shipment events distinguish a scheduled attempt, address change, payment link, return and opt-out. None demonstrates delivery. See [decisions](decisions.md) for limits.

## Requests and responses


Captured 2026-12-22T15:48:47+05:30 against https://d2fx6o52qv8n2b.cloudfront.net.
Requests use JSON and bearer auth after tenant creation. Strings and sensitive numbers are replaced by types. Only the first data row is shown. AWB and PIN stand for path parameters. Each write pair uses one Idempotency-Key. The webhook uses a reserved invalid domain and is registered last.

### POST sandbox/tenants

Request `{"name":"<str>"}`

HTTP 201 `{"api_key":"<str>","ndr_events":2000,"tenant_id":"<str>"}`

### GET ndr without bearer

Request has no body.

HTTP 401 `{"error":{"code":"UNAUTHORIZED","message":"<str>"}}`

### GET ndr?status=open&page=1&per_page=50

Request has no body.

HTTP 200 `{"data":[{"address":{"city":"<str>","line1":"<str>","pincode":"<str>"},"attempt_no":2,"attempted_at":"<str>","awb":"<str>","brand":"<str>","cod_amount":"<number>","courier_remark":"<str>","customer":{"name":"<str>","phone":"<str>","preferred_language":null},"items":[{"name":"<str>","qty":"<number>","sku":"<str>"}],"ndr_id":"<str>","payment_mode":"COD","reason_code":"CUSTOMER_NOT_REACHABLE"}],"next_page":2,"page":1,"per_page":50,"total":2000}`

### POST sandbox/ndr

Request `{"customer_name":"<str>","language":"en","reason_code":"CUSTOMER_NOT_REACHABLE"}`

HTTP 201 `{"address":{"city":"<str>","line1":"<str>","pincode":"<str>"},"attempt_no":2,"attempted_at":"<str>","awb":"<str>","brand":"<str>","cod_amount":"<number>","courier_remark":"<str>","customer":{"name":"<str>","phone":"<str>","preferred_language":"en"},"items":[{"name":"<str>","qty":"<number>","sku":"<str>"}],"ndr_id":"<str>","payment_mode":"COD","reason_code":"CUSTOMER_NOT_REACHABLE"}`

### GET ndr?awb=AWB

Request has no body.

HTTP 200 `{"data":[{"address":{"city":"<str>","line1":"<str>","pincode":"<str>"},"attempt_no":2,"attempted_at":"<str>","awb":"<str>","brand":"<str>","cod_amount":"<number>","courier_remark":"<str>","customer":{"name":"<str>","phone":"<str>","preferred_language":"en"},"items":[{"name":"<str>","qty":"<number>","sku":"<str>"}],"ndr_id":"<str>","payment_mode":"COD","reason_code":"CUSTOMER_NOT_REACHABLE","status":"open"}],"next_page":null,"page":1,"per_page":1,"total":1}`

### GET shipments/UNKNOWN

Request has no body.

HTTP 404 `{"error":{"code":"NOT_FOUND","message":"<str>"}}`

### GET pincodes/PIN (known)

Request has no body.

HTTP 200 `{"pincode":"<str>","serviceable":true,"valid":true}`

### GET pincodes/PIN (unknown)

Request has no body.

HTTP 200 `{"pincode":"<str>","serviceable":false,"valid":true}`

### GET pincodes/PIN (short)

Request has no body.

HTTP 500 `{"error":{"code":"INTERNAL","message":"<str>"}}`

HTTP 200 `{"pincode":"<str>","serviceable":false,"valid":false}`

### POST shipments/AWB/reattempt invalid input

Request `{"date":"<str>","note":"<str>","slot":"morning"}`

HTTP 422 `{"error":{"code":"BAD_DATE","message":"<str>"}}`

### POST shipments/AWB/address invalid input

Request `{"city":"<str>","landmark":"<str>","line1":"<str>","pincode":"<str>"}`

HTTP 422 `{"error":{"code":"NOT_SERVICEABLE","message":"<str>"}}`

### POST shipments/AWB/reattempt

Request `{"date":"<str>","note":"<str>","slot":"evening"}`

HTTP 200 `{"address":{"city":"<str>","line1":"<str>","pincode":"<str>"},"awb":"<str>","next_attempt":{"date":"<str>","slot":"evening"},"opted_out":false,"payment_link":null,"payment_mode":"COD","status":"REATTEMPT_SCHEDULED"}`

### POST shipments/AWB/reattempt replay

Request `{"date":"<str>","note":"<str>","slot":"evening"}`

HTTP 200 `{"address":{"city":"<str>","line1":"<str>","pincode":"<str>"},"awb":"<str>","next_attempt":{"date":"<str>","slot":"evening"},"opted_out":false,"payment_link":null,"payment_mode":"COD","status":"REATTEMPT_SCHEDULED"}`

### GET shipments/AWB after reattempt

Request has no body.

HTTP 200 `{"address":{"city":"<str>","line1":"<str>","pincode":"<str>"},"awb":"<str>","brand":"<str>","cod_amount":"<number>","next_attempt":{"date":"<str>","slot":"evening"},"opted_out":false,"payment_mode":"COD","status":"REATTEMPT_SCHEDULED","timeline":[{"at":"<str>","detail":"<str>","event":"DELIVERY_FAILED"},{"at":"<str>","detail":"<str>","event":"REATTEMPT_SCHEDULED"}]}`

Same status and JSON on replay: True. Timeline entries including original failure: 2.

### POST shipments/AWB/address

Request `{"city":"<str>","landmark":"<str>","line1":"<str>","pincode":"<str>"}`

HTTP 200 `{"address":{"city":"<str>","landmark":"<str>","line1":"<str>","pincode":"<str>"},"awb":"<str>","next_attempt":null,"opted_out":false,"payment_link":null,"payment_mode":"COD","status":"NDR"}`

### POST shipments/AWB/address replay

Request `{"city":"<str>","landmark":"<str>","line1":"<str>","pincode":"<str>"}`

HTTP 200 `{"address":{"city":"<str>","landmark":"<str>","line1":"<str>","pincode":"<str>"},"awb":"<str>","next_attempt":null,"opted_out":false,"payment_link":null,"payment_mode":"COD","status":"NDR"}`

### GET shipments/AWB after address

Request has no body.

HTTP 200 `{"address":{"city":"<str>","landmark":"<str>","line1":"<str>","pincode":"<str>"},"awb":"<str>","brand":"<str>","cod_amount":"<number>","next_attempt":null,"opted_out":false,"payment_mode":"COD","status":"NDR","timeline":[{"at":"<str>","detail":"<str>","event":"DELIVERY_FAILED"},{"at":"<str>","detail":"<str>","event":"ADDRESS_UPDATED"}]}`

Same status and JSON on replay: True. Timeline entries including original failure: 2.

### POST shipments/AWB/payment-mode

Request `{"mode":"prepaid"}`

HTTP 200 `{"address":{"city":"<str>","line1":"<str>","pincode":"<str>"},"awb":"<str>","next_attempt":null,"opted_out":false,"payment_link":"<str>","payment_mode":"PREPAID_PENDING","status":"NDR"}`

### POST shipments/AWB/payment-mode replay

Request `{"mode":"prepaid"}`

HTTP 200 `{"address":{"city":"<str>","line1":"<str>","pincode":"<str>"},"awb":"<str>","next_attempt":null,"opted_out":false,"payment_link":"<str>","payment_mode":"PREPAID_PENDING","status":"NDR"}`

### GET shipments/AWB after payment-mode

Request has no body.

HTTP 200 `{"address":{"city":"<str>","line1":"<str>","pincode":"<str>"},"awb":"<str>","brand":"<str>","cod_amount":"<number>","next_attempt":null,"opted_out":false,"payment_link":"<str>","payment_mode":"PREPAID_PENDING","status":"NDR","timeline":[{"at":"<str>","detail":"<str>","event":"DELIVERY_FAILED"},{"at":"<str>","detail":"<str>","event":"PAYMENT_LINK_SENT"}]}`

Same status and JSON on replay: True. Timeline entries including original failure: 2.

### POST shipments/AWB/rto

Request `{"reason":"<str>"}`

HTTP 200 `{"address":{"city":"<str>","line1":"<str>","pincode":"<str>"},"awb":"<str>","next_attempt":null,"opted_out":false,"payment_link":null,"payment_mode":"COD","status":"RTO_CONFIRMED"}`

### POST shipments/AWB/rto replay

Request `{"reason":"<str>"}`

HTTP 200 `{"address":{"city":"<str>","line1":"<str>","pincode":"<str>"},"awb":"<str>","next_attempt":null,"opted_out":false,"payment_link":null,"payment_mode":"COD","status":"RTO_CONFIRMED"}`

### GET shipments/AWB after rto

Request has no body.

HTTP 200 `{"address":{"city":"<str>","line1":"<str>","pincode":"<str>"},"awb":"<str>","brand":"<str>","cod_amount":"<number>","next_attempt":null,"opted_out":false,"payment_mode":"COD","status":"RTO_CONFIRMED","timeline":[{"at":"<str>","detail":"<str>","event":"DELIVERY_FAILED"},{"at":"<str>","detail":"<str>","event":"RTO_CONFIRMED"}]}`

Same status and JSON on replay: True. Timeline entries including original failure: 2.

### POST shipments/AWB/opt-out

Request `{}`

HTTP 200 `{"address":{"city":"<str>","line1":"<str>","pincode":"<str>"},"awb":"<str>","next_attempt":null,"opted_out":true,"payment_link":null,"payment_mode":"COD","status":"NDR"}`

### POST shipments/AWB/opt-out replay

Request `{}`

HTTP 200 `{"address":{"city":"<str>","line1":"<str>","pincode":"<str>"},"awb":"<str>","next_attempt":null,"opted_out":true,"payment_link":null,"payment_mode":"COD","status":"NDR"}`

### GET shipments/AWB after opt-out

Request has no body.

HTTP 200 `{"address":{"city":"<str>","line1":"<str>","pincode":"<str>"},"awb":"<str>","brand":"<str>","cod_amount":"<number>","next_attempt":null,"opted_out":true,"payment_mode":"COD","status":"NDR","timeline":[{"at":"<str>","detail":"<str>","event":"DELIVERY_FAILED"},{"at":"<str>","detail":"<str>","event":"CUSTOMER_OPTED_OUT"}]}`

Same status and JSON on replay: True. Timeline entries including original failure: 2.

### GET ndr?status=closed&page=1&per_page=50

Request has no body.

HTTP 200 `{"data":[{"address":{"city":"<str>","line1":"<str>","pincode":"<str>"},"attempt_no":1,"attempted_at":"<str>","awb":"<str>","brand":"<str>","cod_amount":"<number>","courier_remark":"<str>","customer":{"name":"<str>","phone":"<str>","preferred_language":"hi"},"items":[{"name":"<str>","qty":"<number>","sku":"<str>"}],"ndr_id":"<str>","payment_mode":"COD","reason_code":"CUSTOMER_NOT_REACHABLE"}],"next_page":null,"page":1,"per_page":50,"total":2}`

### POST webhooks

Request `{"url":"<str>"}`

HTTP 200 `{"url":"<str>"}`
