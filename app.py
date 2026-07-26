from flask import Flask, request, jsonify
from policy import decide

app = Flask(__name__)


@app.post("/")
def run_guard():
    body = request.get_json(force=True, silent=True) or {}
    budget_tokens = body.get("budget_tokens")
    steps = body.get("steps", [])

    if not isinstance(budget_tokens, (int, float)):
        return jsonify({"decision": "halt", "reason": "Missing or invalid budget_tokens."}), 400
    if not isinstance(steps, list):
        return jsonify({"decision": "halt", "reason": "steps must be a list."}), 400

    result = decide(int(budget_tokens), steps)
    return jsonify(result)


@app.get("/")
def health():
    return jsonify({"status": "ok"})


if __name__ == "__main__":
    # 0.0.0.0 so it's reachable when deployed, not just from localhost
    app.run(host="0.0.0.0", port=5000)
