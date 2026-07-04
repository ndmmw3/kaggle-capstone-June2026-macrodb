from guardrails import validate, GuardrailRejection

# A normal, allowed request passes:
print(validate("get_series", {"fred_id": "GDPC1"}))

# An injection-style request is denied:
try:
    validate("get_series", {"fred_id": "../../etc/passwd"})
except GuardrailRejection as e:
    print("DENIED:", e)