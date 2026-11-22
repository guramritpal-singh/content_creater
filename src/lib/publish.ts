/** Shapes returned by the /publish and /settings/connectors endpoints. */

export type PublicationStatus = "queued" | "uploading" | "published" | "failed";

export interface PublicationSummary {
  id: string;
  platform: string;
  status: PublicationStatus;
  progress: number;
  error: string | null;
  external_url: string | null;
  title: string;
  published_at: string | null;
  created_at: string;
}

export interface PublishableVideo {
  job_id: string;
  title: string;
  created_at: string;
  size_bytes: number;
  publications: PublicationSummary[];
}

export interface PlatformStatus {
  name: string;
  label: string;
  available: boolean;
  note: string;
  configured: boolean;
  connected: boolean;
  account: string | null;
  problem: string | null;
  redirect_uri?: string;
}

export interface PublishOverview {
  videos: PublishableVideo[];
  platforms: PlatformStatus[];
}

export interface PublishDetail {
  job_id: string;
  topic: string;
  size_bytes: number;
  defaults: { title: string; description: string; tags: string[] };
  publications: PublicationSummary[];
  platforms: PlatformStatus[];
}

export interface ConnectorField {
  name: string;
  purpose: string;
  set: boolean;
  source: "database" | "env" | null;
}

export interface Connector {
  name: string;
  label: string;
  available: boolean;
  note: string;
  fields: ConnectorField[];
  redirect_uri: string;
  setup_url: string | null;
}

export const megabytes = (bytes: number) => `${(bytes / 1_000_000).toFixed(1)} MB`;

/** "YouTube · Uploading 40%" and so on, for the pills in the queue. */
export function describePublication(p: PublicationSummary, label: string): string {
  switch (p.status) {
    case "queued":
      return `${label} · Waiting`;
    case "uploading":
      return `${label} · Uploading ${p.progress}%`;
    case "published":
      return `${label} · Published`;
    default:
      return `${label} · Failed`;
  }
}
