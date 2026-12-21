import { useQuery } from "@tanstack/react-query";

import { ApiClientError, apiFetch } from "@/lib/api-client";
import type {
  HealthResponse,
  ReadinessResponse,
  SystemInfoResponse,
} from "@/types/api";

export const systemKeys = {
  all: ["system"] as const,
  health: () => [...systemKeys.all, "health"] as const,
  readiness: () => [...systemKeys.all, "readiness"] as const,
  info: () => [...systemKeys.all, "info"] as const,
};

export function useSystemHealth() {
  return useQuery<HealthResponse, ApiClientError>({
    queryKey: systemKeys.health(),
    queryFn: () => apiFetch<HealthResponse>("/api/v1/health"),
    refetchInterval: 30_000,
    retry: false,
  });
}

export function useSystemReadiness() {
  return useQuery<ReadinessResponse, ApiClientError>({
    queryKey: systemKeys.readiness(),
    queryFn: () => apiFetch<ReadinessResponse>("/api/v1/ready"),
    retry: 1,
  });
}

export function useSystemInfo() {
  return useQuery<SystemInfoResponse, ApiClientError>({
    queryKey: systemKeys.info(),
    queryFn: () => apiFetch<SystemInfoResponse>("/api/v1/system/info"),
    staleTime: 60_000,
    retry: 1,
  });
}
