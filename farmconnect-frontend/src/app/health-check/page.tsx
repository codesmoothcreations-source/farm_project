"use client";

import { useEffect, useState } from "react";
import { env } from "@/lib/config/env";

interface HealthResponse {
  status: string;
  env: string;
}

export default function HealthCheckPage() {
  const [data, setData] = useState<HealthResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    async function checkHealth() {
      try {
        const res = await fetch(`${env.apiUrl}/health`);

        if (!res.ok) {
          throw new Error(`Backend returned ${res.status}`);
        }

        const json = (await res.json()) as HealthResponse;

        if (!cancelled) {
          setData(json);
        }
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Unknown error");
        }
      }
    }

    checkHealth();

    return () => {
      cancelled = true;
    };
  }, []);

  if (error) {
    return (
      <div>
        <p>Health check failed</p>
        <pre>{error}</pre>
      </div>
    );
  }

  if (!data) {
    return <div>Checking backend...</div>;
  }

  return (
    <div>
      <p>Backend status: {data.status}</p>
      <p>Environment: {data.env}</p>
    </div>
  );
}