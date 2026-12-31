import { zodResolver } from "@hookform/resolvers/zod";
import { CloudUpload } from "@mui/icons-material";
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  Chip,
  Grid,
  LinearProgress,
  MenuItem,
  Stack,
  TextField,
  Typography,
} from "@mui/material";
import { useRef, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { useNavigate } from "react-router-dom";
import { z } from "zod";
import { api, errorMessage } from "../api/client";
import { useStandards, useTemplates } from "../api/hooks";
import { ErrorAlert, PageHeader, humanize } from "../components/common";
import { ARCH_TYPES } from "./ArchitecturesPage";

export const ACCEPT = [
  ".png",
  ".jpg",
  ".jpeg",
  ".pdf",
  ".svg",
  ".drawio",
  ".xml",
  ".vsdx",
];
export const MAX_MB = 25;

const schema = z.object({
  name: z.string().min(3, "At least 3 characters").max(300),
  description: z.string().max(5000),
  domain: z.string().min(2, "Required"),
  application: z.string().max(200),
  business_owner: z.string().min(3, "Required"),
  solution_architect: z.string().min(3, "Required"),
  technology_stack: z.string(),
  architecture_type: z.enum(ARCH_TYPES as [string, ...string[]]),
  environment: z.enum(["dev", "test", "uat", "prod"]),
  template_id: z.string().optional(),
  applicable_standards: z.array(z.string()),
  document_version: z
    .string()
    .regex(/^\d{1,3}\.\d{1,3}$/, "Use a version like 1.0"),
});
type FormValues = z.infer<typeof schema>;

function fileProblem(f: File): string | null {
  if (!f.name.includes(".")) return `${f.name}: this file has no extension`;
  const ext = "." + (f.name.split(".").pop() ?? "").toLowerCase();
  if (!ACCEPT.includes(ext)) return `${f.name}: ${ext} files are not supported`;
  if (f.size > MAX_MB * 1024 * 1024)
    return `${f.name}: larger than ${MAX_MB} MB`;
  if (f.size === 0) return `${f.name}: file is empty`;
  return null;
}

/** Client-side check; the reference lets support match the message to the browser console entry. */
export function validateFile(f: File): string | null {
  const problem = fileProblem(f);
  if (!problem) return null;
  const ref = `C-${crypto.randomUUID().slice(0, 8)}`;
  console.warn(`[upload ${ref}] ${problem}`);
  return `${problem} (ref ${ref})`;
}

export function DocumentUpload({
  architectureId,
  onUploaded,
}: {
  architectureId: string;
  onUploaded?: (count: number) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [messages, setMessages] = useState<{ ok: boolean; text: string }[]>([]);
  const [drag, setDrag] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  async function upload(files: FileList | File[]) {
    setBusy(true);
    const out: { ok: boolean; text: string }[] = [];
    for (const f of Array.from(files)) {
      const invalid = validateFile(f);
      if (invalid) {
        out.push({ ok: false, text: invalid });
        continue;
      }
      const fd = new FormData();
      fd.append("file", f);
      try {
        const { data } = await api.post(
          `/architectures/${architectureId}/documents`,
          fd,
        );
        out.push({
          ok: true,
          text: `${f.name}: uploaded, malware scan ${data.malware_scan_status}`,
        });
      } catch (e) {
        out.push({ ok: false, text: `${f.name}: ${errorMessage(e)}` });
      }
    }
    setMessages((m) =>
      out.some((x) => x.ok)
        ? [...m.filter((x) => x.ok), ...out]
        : [...m, ...out],
    );
    setBusy(false);
    onUploaded?.(out.filter((m) => m.ok).length);
  }
  return (
    <Box>
      <Box
        role="button"
        tabIndex={0}
        aria-label="Upload architecture diagrams"
        onClick={() => input.current?.click()}
        onKeyDown={(e) =>
          (e.key === "Enter" || e.key === " ") && input.current?.click()
        }
        onDragOver={(e) => {
          e.preventDefault();
          setDrag(true);
        }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDrag(false);
          upload(e.dataTransfer.files);
        }}
        sx={{
          border: "2px dashed",
          borderColor: drag ? "primary.main" : "divider",
          borderRadius: 3,
          p: 4,
          textAlign: "center",
          cursor: "pointer",
          bgcolor: drag ? "action.hover" : undefined,
          transition: "all .2s",
        }}
      >
        <CloudUpload color="primary" sx={{ fontSize: 48 }} />
        <Typography fontWeight={600}>
          Drop diagrams here or click to browse
        </Typography>
        <Typography variant="body2" color="text.secondary">
          PNG, JPG, PDF, SVG, draw.io XML, Visio VSDX · up to {MAX_MB} MB ·
          malware-scanned before storage
        </Typography>
        <input
          ref={input}
          hidden
          multiple
          type="file"
          accept={ACCEPT.join(",")}
          onChange={(e) => e.target.files && upload(e.target.files)}
        />
      </Box>
      {busy && <LinearProgress sx={{ mt: 1 }} />}
      {messages.map((m, i) => (
        <Alert key={i} severity={m.ok ? "success" : "error"} sx={{ mt: 1 }}>
          {m.text}
        </Alert>
      ))}
    </Box>
  );
}

export default function SubmitArchitecturePage() {
  const { data: templates } = useTemplates();
  const { data: standards } = useStandards();
  const [created, setCreated] = useState<string | null>(null);
  const [uploaded, setUploaded] = useState(0);
  const [error, setError] = useState<unknown>(null);
  const nav = useNavigate();
  const {
    control,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      name: "",
      description: "",
      domain: "",
      application: "",
      business_owner: "",
      solution_architect: "",
      technology_stack: "",
      architecture_type: "solution",
      environment: "dev",
      template_id: "",
      applicable_standards: [],
      document_version: "1.0",
    },
  });
  async function onSubmit(v: FormValues) {
    try {
      const body = {
        ...v,
        template_id: v.template_id || null,
        technology_stack: v.technology_stack
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
      };
      const { data } = await api.post("/architectures", body);
      setCreated(data.id);
    } catch (e) {
      setError(e);
    }
  }
  const field = (
    name: keyof FormValues,
    label: string,
    props: Record<string, unknown> = {},
  ) => (
    <Controller
      name={name}
      control={control}
      render={({ field: f }) => (
        <TextField
          {...f}
          {...props}
          fullWidth
          label={label}
          error={!!errors[name]}
          helperText={errors[name]?.message as string | undefined}
        />
      )}
    />
  );
  return (
    <Box>
      <PageHeader
        title="Submit architecture"
        subtitle="Step 1: describe the solution. Step 2: upload diagrams. Step 3: evaluate."
      />
      <Stack direction="row" spacing={1} sx={{ mb: 2 }}>
        <Chip color={created ? "success" : "primary"} label="1 · Metadata" />
        <Chip color={created ? "primary" : "default"} label="2 · Diagrams" />
        <Chip label="3 · Evaluate" />
      </Stack>
      <ErrorAlert error={error} />
      {!created ? (
        <Card component="form" onSubmit={handleSubmit(onSubmit)} noValidate>
          <CardContent>
            <Grid container spacing={2}>
              <Grid size={{ xs: 12, md: 6 }}>
                {field("name", "Architecture name *")}
              </Grid>
              <Grid size={{ xs: 12, md: 3 }}>
                {field("domain", "Business domain *", {
                  placeholder: "R&D, Commercial, Manufacturing…",
                })}
              </Grid>
              <Grid size={{ xs: 12, md: 3 }}>
                {field("application", "Application")}
              </Grid>
              <Grid size={12}>
                {field("description", "Description", {
                  multiline: true,
                  minRows: 3,
                })}
              </Grid>
              <Grid size={{ xs: 12, md: 4 }}>
                {field("business_owner", "Business owner *")}
              </Grid>
              <Grid size={{ xs: 12, md: 4 }}>
                {field("solution_architect", "Solution architect *")}
              </Grid>
              <Grid size={{ xs: 12, md: 4 }}>
                {field(
                  "technology_stack",
                  "Technology stack (comma separated)",
                )}
              </Grid>
              <Grid size={{ xs: 12, md: 3 }}>
                {field("architecture_type", "Architecture type *", {
                  select: true,
                  children: ARCH_TYPES.map((t) => (
                    <MenuItem key={t} value={t}>
                      {humanize(t)}
                    </MenuItem>
                  )),
                })}
              </Grid>
              <Grid size={{ xs: 12, md: 3 }}>
                {field("environment", "Environment", {
                  select: true,
                  children: ["dev", "test", "uat", "prod"].map((t) => (
                    <MenuItem key={t} value={t}>
                      {t.toUpperCase()}
                    </MenuItem>
                  )),
                })}
              </Grid>
              <Grid size={{ xs: 12, md: 4 }}>
                {field("template_id", "Architecture template", {
                  select: true,
                  children: [
                    <MenuItem key="" value="">
                      Auto-select by type
                    </MenuItem>,
                    ...(templates ?? []).map((t) => (
                      <MenuItem
                        key={t.id}
                        value={t.id}
                        disabled={!t.current_version}
                      >
                        {t.current_version
                          ? `${t.name} v${t.current_version}`
                          : `${t.name} (no effective version)`}
                      </MenuItem>
                    )),
                  ],
                })}
              </Grid>
              <Grid size={{ xs: 12, md: 2 }}>
                {field("document_version", "Version")}
              </Grid>
              <Grid size={{ xs: 12 }}>
                <Controller
                  name="applicable_standards"
                  control={control}
                  render={({ field: f }) => (
                    <TextField
                      select
                      fullWidth
                      label="Applicable standards"
                      helperText="Optional. Adds standards to the template's own list."
                      value={f.value}
                      onChange={(e) =>
                        f.onChange(
                          typeof e.target.value === "string"
                            ? e.target.value.split(",")
                            : e.target.value,
                        )
                      }
                      slotProps={{
                        select: {
                          multiple: true,
                          renderValue: (v) => (v as string[]).join(", "),
                        },
                      }}
                    >
                      {(standards ?? []).map((st) => (
                        <MenuItem key={st.standard_id} value={st.standard_id}>
                          {st.standard_id} · {st.name}
                        </MenuItem>
                      ))}
                    </TextField>
                  )}
                />
              </Grid>
            </Grid>
          </CardContent>
          <Box sx={{ p: 2, pt: 0, textAlign: "right" }}>
            <Button
              type="submit"
              variant="contained"
              size="large"
              disabled={isSubmitting}
            >
              Save and continue
            </Button>
          </Box>
        </Card>
      ) : (
        <Card>
          <CardContent>
            <DocumentUpload
              architectureId={created}
              onUploaded={(n) => setUploaded((u) => u + n)}
            />
            <Stack
              direction="row"
              spacing={2}
              sx={{ mt: 2, justifyContent: "flex-end", alignItems: "center" }}
            >
              {!uploaded && (
                <Typography variant="body2" color="text.secondary">
                  Upload at least one diagram to continue, or skip and add
                  diagrams later.
                </Typography>
              )}
              {!uploaded && (
                <Button onClick={() => nav(`/architectures/${created}`)}>
                  Skip for now
                </Button>
              )}
              <Button
                variant="contained"
                size="large"
                disabled={!uploaded}
                onClick={() => nav(`/architectures/${created}`)}
              >
                Continue to evaluation
              </Button>
            </Stack>
          </CardContent>
        </Card>
      )}
    </Box>
  );
}
