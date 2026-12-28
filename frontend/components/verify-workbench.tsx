"use client";

import { FormEvent, useState } from "react";


type VerifyResponse = {
  success: boolean;
  exit_code: number;
  stdout: string;
  stderr: string;
};

const starterProof = `import Mathlib

theorem tmp_test (n : Nat) : n + 0 = n := by
  simp
`;


export function VerifyWorkbench() {
  const [code, setCode] = useState(starterProof);
  const [result, setResult] = useState<VerifyResponse | null>(null);
  const [networkError, setNetworkError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setIsSubmitting(true);
    setNetworkError(null);

    try {
      const response = await fetch("http://127.0.0.1:8000/verify", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ code }),
      });

      if (!response.ok) {
        const message = await response.text();
        throw new Error(message || "Verification request failed.");
      }

      const payload = (await response.json()) as VerifyResponse;
      setResult(payload);
    } catch (error) {
      setResult(null);
      setNetworkError(
        error instanceof Error ? error.message : "Unknown request error."
      );
    } finally {
      setIsSubmitting(false);
    }
  }

  const statusName = networkError
    ? "error"
    : result
      ? result.success
        ? "success"
        : "error"
      : "idle";

  const statusLabel = networkError
    ? "Request failed"
    : result
      ? result.success
        ? "Verified"
        : "Lean error"
      : "Waiting for a check";

  return (
    <div className="workspace">
      <section className="panel">
        <div className="panel-header">
          <h2>Lean Input</h2>
          <p>Paste Lean code here and verify it against your local backend.</p>
        </div>
        <form className="editor-body" onSubmit={handleSubmit}>
          <textarea
            className="code-input"
            value={code}
            onChange={(event) => setCode(event.target.value)}
            spellCheck={false}
          />
          <div className="actions">
            <button className="primary-button" type="submit" disabled={isSubmitting}>
              {isSubmitting ? "Checking..." : "Verify Proof"}
            </button>
            <span className="hint">Backend target: `http://127.0.0.1:8000/verify`</span>
          </div>
        </form>
      </section>

      <aside className="panel">
        <div className="panel-header">
          <h3>Verification Result</h3>
          <p>Lean compile status, stdout, stderr, and process exit code.</p>
        </div>
        <div className="result-body">
          <span className={`status-pill ${statusName}`}>{statusLabel}</span>

          <div className="meta-grid">
            <div className="meta-card">
              <strong>Exit Code</strong>
              <pre>{result ? String(result.exit_code) : "No run yet."}</pre>
            </div>
            <div className="meta-card">
              <strong>Stdout</strong>
              <pre>{result?.stdout || "No stdout."}</pre>
            </div>
            <div className="meta-card">
              <strong>Stderr</strong>
              <pre>{networkError || result?.stderr || "No stderr."}</pre>
            </div>
          </div>
        </div>
      </aside>
    </div>
  );
}
