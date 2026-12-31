import { Add, UploadFile } from "@mui/icons-material";
import {
  Alert,
  Box,
  Button,
  Card,
  Chip,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Drawer,
  MenuItem,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  TextField,
  Typography,
} from "@mui/material";
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { useStandard, useStandards } from "../api/hooks";
import {
  DemoChip,
  ErrorAlert,
  Loading,
  PageHeader,
  SeverityChip,
  StatusChip,
  humanize,
} from "../components/common";
import type { Standard } from "../api/types";
import { useAuth } from "../store/auth";

export const STANDARD_DOMAINS = [
  "enterprise_architecture",
  "security",
  "iam",
  "cloud",
  "infrastructure",
  "integration",
  "api",
  "data",
  "ai",
  "nfr",
  "dr",
  "observability",
  "devsecops",
  "cost",
  "regulatory",
];
const DOMAIN_LABEL: Record<string, string> = {
  iam: "IAM",
  api: "API",
  ai: "AI",
  nfr: "NFR",
  dr: "DR",
  devsecops: "DevSecOps",
};
const domainLabel = (d: string) => DOMAIN_LABEL[d] ?? humanize(d);
const VERSION_COLOR: Record<
  string,
  "success" | "info" | "default" | "warning"
> = {
  current: "success",
  scheduled: "info",
  draft: "warning",
  retired: "default",
  approved: "default",
};

export default function StandardsPage() {
  const [domain, setDomain] = useState("");
  const [selected, setSelected] = useState<string | undefined>();
  const [upload, setUpload] = useState<{ id: string; label: string } | null>(
    null,
  );
  const [creating, setCreating] = useState(false);
  const qc = useQueryClient();
  const [approveError, setApproveError] = useState<unknown>(null);
  const [editing, setEditing] = useState(false);
  async function approve(
    standardPk: string,
    versionId: string,
    action: "approve" | "retire" = "approve",
  ) {
    try {
      await api.post(
        `/standards/${standardPk}/versions/${versionId}/${action}`,
      );
      setApproveError(null);
      await qc.invalidateQueries();
    } catch (e) {
      setApproveError(e);
    }
  }
  const { data, isLoading, error } = useStandards(domain || undefined);
  const { data: detail } = useStandard(selected);
  const can = useAuth((s) => s.can);
  const me = useAuth((s) => s.user?.email);
  return (
    <Box>
      <PageHeader
        title="Standards knowledge base"
        subtitle="Versioned enterprise standards. Approved, effective versions are indexed for RAG retrieval."
        actions={
          <Stack direction="row" spacing={1}>
            <TextField
              select
              size="small"
              label="Domain"
              value={domain}
              onChange={(e) => setDomain(e.target.value)}
              sx={{ minWidth: 180 }}
            >
              <MenuItem value="">All</MenuItem>
              {STANDARD_DOMAINS.map((d) => (
                <MenuItem key={d} value={d}>
                  {domainLabel(d)}
                </MenuItem>
              ))}
            </TextField>
            {can("standard:manage") && (
              <Button
                variant="contained"
                startIcon={<Add />}
                onClick={() => setCreating(true)}
              >
                New standard
              </Button>
            )}
          </Stack>
        }
      />
      {isLoading && <Loading />}
      <ErrorAlert error={error} />
      <Card>
        <Table aria-label="Standards">
          <TableHead>
            <TableRow>
              <TableCell>ID</TableCell>
              <TableCell>Name</TableCell>
              <TableCell>Domain</TableCell>
              <TableCell>Severity</TableCell>
              <TableCell>Version</TableCell>
              <TableCell>Effective</TableCell>
              <TableCell>Status</TableCell>
              <TableCell />
            </TableRow>
          </TableHead>
          <TableBody>
            {data?.map((s) => (
              <TableRow
                key={s.id}
                hover
                sx={{ cursor: "pointer" }}
                onClick={() => {
                  setSelected(s.id);
                  setApproveError(null);
                }}
              >
                <TableCell>
                  <Stack direction="row" spacing={1} alignItems="center">
                    <code>{s.standard_id}</code>
                    {s.is_demo && <DemoChip />}
                  </Stack>
                </TableCell>
                <TableCell>{s.name}</TableCell>
                <TableCell>{domainLabel(s.domain)}</TableCell>
                <TableCell>
                  <SeverityChip severity={s.severity} />
                </TableCell>
                <TableCell>
                  {s.versions.some((v) => v.state === "current")
                    ? `v${s.version}`
                    : "No effective version"}
                  {s.versions
                    .filter((v) => v.state === "scheduled")
                    .map((v) => (
                      <Chip
                        key={v.id}
                        size="small"
                        color="info"
                        sx={{ ml: 0.5 }}
                        label={`v${v.version} from ${v.effective_date}`}
                      />
                    ))}
                </TableCell>
                <TableCell>{s.effective_date}</TableCell>
                <TableCell>
                  <StatusChip
                    status={
                      s.versions.some((v) => v.state === "current")
                        ? "approved"
                        : s.versions.some((v) => v.state === "scheduled")
                          ? "scheduled"
                          : s.approval_status
                    }
                  />
                </TableCell>
                <TableCell onClick={(e) => e.stopPropagation()}>
                  {can("standard:manage") && (
                    <Button
                      size="small"
                      startIcon={<UploadFile />}
                      onClick={() =>
                        setUpload({
                          id: s.id,
                          label: `${s.standard_id} · ${s.name}`,
                        })
                      }
                    >
                      New version
                    </Button>
                  )}
                </TableCell>
              </TableRow>
            ))}
            {data && !data.length && (
              <TableRow>
                <TableCell colSpan={8}>
                  <Typography variant="body2" color="text.secondary">
                    No standards in this domain yet.
                  </Typography>
                </TableCell>
              </TableRow>
            )}
          </TableBody>
        </Table>
      </Card>
      <Drawer
        anchor="right"
        open={!!selected}
        onClose={() => setSelected(undefined)}
        PaperProps={{ sx: { width: { xs: "100%", md: 640 }, p: 3 } }}
      >
        {detail && (
          <Box>
            <Stack direction="row" spacing={1} sx={{ alignItems: "center" }}>
              <Typography variant="h5" sx={{ flex: 1 }}>
                {detail.standard_id} · {detail.name}
              </Typography>
              {can("standard:manage") && (
                <Button size="small" onClick={() => setEditing(true)}>
                  Edit details
                </Button>
              )}
            </Stack>
            {editing && (
              <EditStandardDialog
                s={detail}
                onClose={() => setEditing(false)}
              />
            )}
            <Stack direction="row" spacing={1} sx={{ my: 1 }}>
              <SeverityChip severity={detail.severity} />
              <Chip size="small" label={detail.classification} />
              <Chip size="small" label={`Owner: ${detail.owner ?? "–"}`} />
            </Stack>
            <Typography variant="subtitle2" sx={{ mt: 2 }}>
              Versions
            </Typography>
            <ErrorAlert error={approveError} />
            <Typography variant="caption" color="text.secondary">
              New versions start as draft; a second standards manager approves
              them.
            </Typography>
            {detail.versions.map((v) => (
              <Stack
                key={v.id}
                direction="row"
                spacing={1}
                alignItems="center"
                sx={{ my: 0.5 }}
              >
                <Chip
                  size="small"
                  color={
                    VERSION_COLOR[v.state ?? v.approval_status] ?? "default"
                  }
                  label={`v${v.version} · ${v.state ?? v.approval_status}`}
                />
                {v.approval_status === "draft" &&
                  can("standard:manage") &&
                  v.created_by !== me && (
                    <Button
                      size="small"
                      onClick={() => approve(detail.id, v.id)}
                    >
                      Approve
                    </Button>
                  )}
                {v.approval_status === "draft" && v.created_by === me && (
                  <Typography variant="caption" color="text.secondary">
                    Your draft: a second standards manager approves it
                  </Typography>
                )}
                {v.approval_status === "approved" && can("standard:manage") && (
                  <Button
                    size="small"
                    color="warning"
                    onClick={() => approve(detail.id, v.id, "retire")}
                  >
                    Retire
                  </Button>
                )}
                <Typography variant="body2">
                  effective {v.effective_date} · {v.chunk_count}{" "}
                  {v.approval_status === "approved"
                    ? "indexed chunks"
                    : v.approval_status === "retired"
                      ? "chunks (retired, not searchable)"
                      : "chunks (not searchable until approved)"}
                  {v.source_file_name ? ` · ${v.source_file_name}` : ""}
                </Typography>
              </Stack>
            ))}
            <Typography variant="subtitle2" sx={{ mt: 2 }}>
              {detail.versions.some((v) => v.state === "current")
                ? "Current content"
                : detail.versions.length > 0 &&
                    detail.versions.every(
                      (v) => v.approval_status === "retired",
                    )
                  ? "Latest version content (retired)"
                  : "Latest version content (not yet effective)"}
            </Typography>
            {detail.current_content || detail.content ? (
              <Box
                component="pre"
                sx={{
                  whiteSpace: "pre-wrap",
                  bgcolor: "action.hover",
                  p: 2,
                  borderRadius: 2,
                  fontSize: 13,
                  maxHeight: 480,
                  overflow: "auto",
                }}
              >
                {detail.current_content || detail.content}
              </Box>
            ) : (
              <Alert severity="info">
                No approved version is effective yet.
              </Alert>
            )}
            {detail.current_content && detail.current_content_truncated && (
              <Typography variant="caption" color="text.secondary">
                Showing the first{" "}
                {Array.from(detail.current_content).length.toLocaleString()} of{" "}
                {detail.current_content_length!.toLocaleString()} characters.
              </Typography>
            )}
          </Box>
        )}
      </Drawer>
      {upload && (
        <UploadDialog
          key={upload.id}
          standardId={upload.id}
          label={upload.label}
          onClose={() => setUpload(null)}
        />
      )}
      {creating && <CreateStandardDialog onClose={() => setCreating(false)} />}
    </Box>
  );
}

function UploadDialog({
  standardId,
  label,
  onClose,
}: {
  standardId: string;
  label: string;
  onClose: () => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [version, setVersion] = useState("");
  const [effective, setEffective] = useState(
    new Date().toISOString().slice(0, 10),
  );
  const [status, setStatus] = useState("draft");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const qc = useQueryClient();
  async function submit() {
    setBusy(true);
    const fd = new FormData();
    fd.append("file", file!);
    fd.append("version", version);
    fd.append("effective_date", effective);
    fd.append("approval_status", status);
    try {
      await api.post(`/standards/${standardId}/documents`, fd);
      await Promise.all([
        qc.invalidateQueries({ queryKey: ["standards"] }),
        qc.invalidateQueries({
          queryKey: ["standard", standardId],
          refetchType: "all",
        }),
      ]);
      onClose();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Dialog open={!!standardId} onClose={onClose} fullWidth>
      <DialogTitle>Upload a new version of {label}</DialogTitle>
      <DialogContent>
        <ErrorAlert error={error} />
        <Stack spacing={2} sx={{ mt: 1 }}>
          <Button variant="outlined" component="label">
            {file
              ? file.name
              : "Choose PDF, DOCX, PPTX, XLSX, Markdown, HTML or TXT"}
            <input
              hidden
              type="file"
              accept=".pdf,.docx,.pptx,.xlsx,.md,.markdown,.txt,.html,.htm"
              onChange={(e) => {
                setFile(e.target.files?.[0] ?? null);
                setError(null);
                e.target.value = "";
              }}
            />
          </Button>
          <TextField
            label="Version (e.g. 2.1)"
            value={version}
            onChange={(e) => setVersion(e.target.value)}
          />
          <TextField
            type="date"
            label="Effective date"
            value={effective}
            onChange={(e) => setEffective(e.target.value)}
            slotProps={{ inputLabel: { shrink: true } }}
          />
          <TextField
            select
            label="Approval status"
            value={status}
            onChange={(e) => setStatus(e.target.value)}
          >
            {["draft", "retired"].map((s) => (
              <MenuItem key={s} value={s}>
                {s}
              </MenuItem>
            ))}
          </TextField>
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button
          variant="contained"
          disabled={busy || !file || !/^\d+\.\d+$/.test(version)}
          onClick={submit}
        >
          {busy ? "Uploading…" : "Upload and index"}
        </Button>
      </DialogActions>
    </Dialog>
  );
}

function CreateStandardDialog({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const [form, setForm] = useState({
    standard_id: "",
    name: "",
    domain: "security",
    classification: "mandatory",
    severity: "high",
    owner: "",
    version: "1.0",
    effective_date: new Date().toISOString().slice(0, 10),
    approval_status: "draft",
    content: "",
  });
  const [error, setError] = useState<unknown>(null);
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) =>
    setForm({ ...form, [k]: e.target.value });
  const valid =
    /^[A-Z]{2,5}-\d{3}$/.test(form.standard_id) &&
    form.name.trim().length >= 3 &&
    form.content.trim().length >= 20 &&
    /^\d+\.\d+$/.test(form.version);
  async function submit() {
    try {
      await api.post("/standards", form);
      await qc.invalidateQueries({ queryKey: ["standards"] });
      onClose();
    } catch (e) {
      setError(e);
    }
  }
  const select = (
    k: keyof typeof form,
    label: string,
    options: string[],
    fmt: (x: string) => string = humanize,
  ) => (
    <TextField select fullWidth label={label} value={form[k]} onChange={set(k)}>
      {options.map((o) => (
        <MenuItem key={o} value={o}>
          {fmt(o)}
        </MenuItem>
      ))}
    </TextField>
  );
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="md">
      <DialogTitle>New standard</DialogTitle>
      <DialogContent>
        <ErrorAlert error={error} />
        <Stack spacing={2} sx={{ mt: 1 }}>
          <Stack direction="row" spacing={2}>
            <TextField
              label="Standard ID"
              helperText="e.g. SEC-021"
              value={form.standard_id}
              onChange={(e) =>
                setForm({ ...form, standard_id: e.target.value.toUpperCase() })
              }
            />
            <TextField
              fullWidth
              label="Name"
              value={form.name}
              onChange={set("name")}
            />
          </Stack>
          <Stack direction="row" spacing={2}>
            {select("domain", "Domain", STANDARD_DOMAINS, domainLabel)}
            {select("classification", "Classification", [
              "mandatory",
              "recommended",
              "optional",
            ])}
            {select("severity", "Severity", [
              "critical",
              "high",
              "medium",
              "low",
              "informational",
            ])}
          </Stack>
          <Stack direction="row" spacing={2}>
            <TextField
              label="Version"
              value={form.version}
              onChange={set("version")}
            />
            <TextField
              type="date"
              label="Effective date"
              value={form.effective_date}
              onChange={set("effective_date")}
              slotProps={{ inputLabel: { shrink: true } }}
            />
            {select("approval_status", "Approval status", ["draft", "retired"])}
            <TextField
              fullWidth
              label="Owner"
              value={form.owner}
              onChange={set("owner")}
            />
          </Stack>
          <TextField
            label="Standard text"
            multiline
            minRows={6}
            helperText="At least 20 characters; indexed for RAG retrieval once approved and effective"
            value={form.content}
            onChange={set("content")}
          />
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button variant="contained" disabled={!valid} onClick={submit}>
          Create standard
        </Button>
      </DialogActions>
    </Dialog>
  );
}

function EditStandardDialog({
  s,
  onClose,
}: {
  s: Standard;
  onClose: () => void;
}) {
  const qc = useQueryClient();
  const [form, setForm] = useState({
    name: s.name,
    owner: s.owner ?? "",
    severity: s.severity,
    classification: s.classification,
  });
  const [error, setError] = useState<unknown>(null);
  async function save() {
    const before: Record<string, unknown> = {
      name: s.name,
      owner: s.owner ?? "",
      severity: s.severity,
      classification: s.classification,
    };
    const changes = Object.fromEntries(
      Object.entries(form).filter(([k, v]) => v !== before[k]),
    );
    try {
      if (Object.keys(changes).length)
        await api.patch(`/standards/${s.id}`, changes);
      qc.invalidateQueries();
      onClose();
    } catch (e) {
      setError(e);
    }
  }
  return (
    <Dialog open onClose={onClose} fullWidth>
      <DialogTitle>Edit {s.standard_id}</DialogTitle>
      <DialogContent>
        <ErrorAlert error={error} />
        <Stack spacing={2} sx={{ mt: 1 }}>
          <TextField
            label="Name"
            value={form.name}
            onChange={(e) => setForm({ ...form, name: e.target.value })}
          />
          <TextField
            label="Owner"
            value={form.owner}
            onChange={(e) => setForm({ ...form, owner: e.target.value })}
          />
          <TextField
            select
            label="Severity"
            value={form.severity}
            onChange={(e) => setForm({ ...form, severity: e.target.value })}
          >
            {["critical", "high", "medium", "low", "informational"].map((v) => (
              <MenuItem key={v} value={v}>
                {humanize(v)}
              </MenuItem>
            ))}
          </TextField>
          <TextField
            select
            label="Classification"
            value={form.classification}
            onChange={(e) =>
              setForm({ ...form, classification: e.target.value })
            }
          >
            {["mandatory", "recommended", "optional"].map((v) => (
              <MenuItem key={v} value={v}>
                {humanize(v)}
              </MenuItem>
            ))}
          </TextField>
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button
          variant="contained"
          disabled={form.name.trim().length < 3}
          onClick={save}
        >
          Save
        </Button>
      </DialogActions>
    </Dialog>
  );
}
