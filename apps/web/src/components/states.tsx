import type { ReactNode } from "react";
import { ApiError } from "@/api/client";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";

export function LoadingRows({ label }: { label: string }) {
  return (
    <div aria-busy="true" className="space-y-2">
      <p className="sr-only">Loading {label}</p>
      {Array.from({ length: 4 }, (_, index) => (
        <div key={index} className="h-11 animate-pulse rounded-md bg-muted motion-reduce:animate-none" />
      ))}
    </div>
  );
}

export function EmptyState({ title, body, action }: { title: string; body: string; action?: ReactNode }) {
  return (
    <div className="rounded-lg border border-dashed border-input px-4 py-8">
      <h2 className="text-section font-semibold">{title}</h2>
      <p className="mt-2 max-w-[72ch] text-sm text-muted-foreground">{body}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ErrorAlert({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const known = error instanceof ApiError ? error : null;
  return (
    <Alert variant="destructive">
      <AlertTitle>{known?.message || "The request failed."}</AlertTitle>
      <AlertDescription className="space-y-2">
        {known && (
          <p className="font-mono text-xs">
            {known.code}
            {known.traceId ? ` · ${known.traceId}` : ""}
          </p>
        )}
        {known?.retryable && onRetry && (
          <Button type="button" variant="outline" onClick={onRetry}>
            Retry
          </Button>
        )}
      </AlertDescription>
    </Alert>
  );
}
