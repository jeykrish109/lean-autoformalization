import json
import urllib.request

url = "http://127.0.0.1:8000/formalize"

tests = [
    "Every even natural number has an even square.",
    "The product of two odd natural numbers is odd.",
    "The product of two odd natural numbers is odd.",
    "For every natural number, there exists a natural number greater than it."
]

fields = [
    "best_candidate",
    "timings",
    "counterexample_checks",
    "semantic_match_score"
]

for i, theorem in enumerate(tests, 1):
    print("=" * 60)
    print(f"TEST {i}: {theorem}", flush=True)

    data = json.dumps({"theorem": theorem}).encode()

    request = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"}
    )

    try:
        with urllib.request.urlopen(request, timeout=600) as response:
            result = json.load(response)

        print("Candidates:", len(result["candidates"]))

        for field in fields:
            print(field)
            print(json.dumps(result.get(field), indent=2, ensure_ascii=False))

    except Exception as error:
        print("Error:", error)

print("All tests completed.")