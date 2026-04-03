import { useState, useRef } from "react";
import ClientLayout from "@/components/ClientLayout";
import { Upload, CheckCircle, ArrowLeft, FileText, Info, X } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { apiSubmitRequest } from "@/lib/api";

const NewShipment = () => {
  const [submitted, setSubmitted] = useState(false);
  const [type, setType] = useState<string>("Import");
  const [description, setDescription] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<{ submitted: number; created: Array<{ invoice_id: string; processing_status: string; file_name: string }> } | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const navigate = useNavigate();

  const addFiles = (newFiles: FileList | null) => {
    if (!newFiles) return;
    const pdfs = Array.from(newFiles).filter((f) => f.name.toLowerCase().endsWith(".pdf"));
    if (pdfs.length === 0) return;
    setFiles((prev) => [...prev, ...pdfs]);
    setError("");
  };

  const removeFile = (index: number) => {
    setFiles((prev) => prev.filter((_, i) => i !== index));
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (files.length === 0) {
      setError("Please upload at least one PDF invoice.");
      return;
    }
    setError("");
    setIsSubmitting(true);
    try {
      const res = await apiSubmitRequest(files, type, undefined, description);
      if (res.created.length > 0) {
        setResult({ submitted: res.submitted, created: res.created });
        setSubmitted(true);
      } else if (res.failures.length > 0) {
        setError(res.failures[0].error || "Failed to process the files.");
      }
    } catch (err: any) {
      setError(err.message || "Submission failed. Please try again.");
    } finally {
      setIsSubmitting(false);
    }
  };

  if (submitted && result) {
    return (
      <ClientLayout title="New Shipment" subtitle="Submit a new trade request">
        <div className="max-w-lg mx-auto mt-16">
          <div className="bg-card border border-border rounded-xl p-8 text-center">
            <div className="h-14 w-14 rounded-full bg-success/10 flex items-center justify-center mx-auto mb-5">
              <CheckCircle className="h-7 w-7 text-success" />
            </div>
            <h2 className="text-lg font-semibold text-foreground mb-2">Request Received</h2>
            <p className="text-sm text-muted-foreground leading-relaxed mb-6">
              Your shipment request has been received and is being processed by our AI engine. You'll receive status updates via email.
            </p>
            <div className="bg-muted/50 rounded-lg p-4 mb-6 space-y-3">
              <div className="flex justify-between text-sm">
                <span className="text-muted-foreground">Files Submitted</span>
                <span className="font-medium text-foreground">{result.submitted}</span>
              </div>
              <div className="flex justify-between text-sm">
                <span className="text-muted-foreground">Type</span>
                <span className="font-medium text-foreground">{type}</span>
              </div>
              {result.created.map((item, i) => (
                <div key={i} className="border-t border-border pt-2 space-y-1.5">
                  <div className="flex justify-between text-sm">
                    <span className="text-muted-foreground">Invoice ID</span>
                    <span className="font-mono font-medium text-foreground">{item.invoice_id}</span>
                  </div>
                  <div className="flex justify-between text-sm">
                    <span className="text-muted-foreground">File</span>
                    <span className="text-xs text-foreground">{item.file_name}</span>
                  </div>
                  <div className="flex justify-between text-sm">
                    <span className="text-muted-foreground">Status</span>
                    <span className="inline-flex items-center px-2 py-0.5 rounded text-xs font-medium bg-accent/10 text-accent">
                      {item.processing_status}
                    </span>
                  </div>
                </div>
              ))}
            </div>
            <div className="flex gap-3">
              <button
                onClick={() => navigate("/dashboard")}
                className="flex-1 py-2.5 px-4 text-sm font-medium rounded-lg border border-border text-foreground hover:bg-muted transition-colors"
              >
                Back to Dashboard
              </button>
              <button
                onClick={() => { setSubmitted(false); setFiles([]); setDescription(""); setResult(null); }}
                className="flex-1 py-2.5 px-4 text-sm font-medium rounded-lg bg-primary text-primary-foreground hover:opacity-90 transition-opacity"
              >
                Submit Another
              </button>
            </div>
          </div>
        </div>
      </ClientLayout>
    );
  }

  return (
    <ClientLayout title="New Shipment" subtitle="Submit a new trade request">
      <div className="max-w-xl mx-auto">
        <button onClick={() => navigate("/dashboard")} className="flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground mb-6 transition-colors">
          <ArrowLeft className="h-4 w-4" /> Back to dashboard
        </button>

        <form onSubmit={handleSubmit} className="bg-card border border-border rounded-xl overflow-hidden">
          <div className="px-6 py-5 border-b border-border">
            <h2 className="text-sm font-semibold text-foreground">Shipment Details</h2>
            <p className="text-xs text-muted-foreground mt-0.5">Provide information about your shipment for pre-clearance</p>
          </div>

          <div className="p-6 space-y-5">
            {/* Type */}
            <div>
              <label className="block text-sm font-medium text-foreground mb-2">Shipment Type</label>
              <div className="grid grid-cols-3 gap-2">
                {["Import", "Export", "Domestic"].map((t) => (
                  <button
                    key={t}
                    type="button"
                    onClick={() => setType(t)}
                    className={`py-3 text-sm rounded-lg border-2 transition-all font-medium ${
                      type === t
                        ? "bg-primary text-primary-foreground border-primary"
                        : "bg-background text-foreground border-border hover:border-muted-foreground/30"
                    }`}
                  >
                    {t}
                  </button>
                ))}
              </div>
            </div>

            {/* Upload */}
            <div>
              <label className="block text-sm font-medium text-foreground mb-2">Upload Invoices</label>
              <label className="block border-2 border-dashed border-border rounded-xl p-8 text-center hover:border-accent/50 transition-all cursor-pointer group">
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".pdf"
                  multiple
                  className="hidden"
                  onChange={(e) => {
                    addFiles(e.target.files);
                    // Reset so re-selecting the same file works
                    if (fileInputRef.current) fileInputRef.current.value = "";
                  }}
                />
                <div className="h-12 w-12 rounded-xl bg-muted flex items-center justify-center mx-auto mb-3 group-hover:bg-accent/10 transition-colors">
                  <Upload className="h-6 w-6 text-muted-foreground group-hover:text-accent transition-colors" />
                </div>
                <p className="text-sm font-medium text-foreground mb-1">
                  {files.length > 0 ? "Click to add more invoices" : "Drop your invoices here or click to upload"}
                </p>
                <p className="text-xs text-muted-foreground">PDF format, up to 10MB each &middot; Multiple files supported</p>
              </label>

              {/* File list */}
              {files.length > 0 && (
                <div className="mt-3 space-y-2">
                  {files.map((f, i) => (
                    <div key={i} className="flex items-center justify-between px-4 py-2.5 rounded-lg border border-border bg-muted/30">
                      <div className="flex items-center gap-3 min-w-0">
                        <div className="h-8 w-8 rounded-lg bg-accent/10 flex items-center justify-center flex-shrink-0">
                          <FileText className="h-4 w-4 text-accent" />
                        </div>
                        <div className="min-w-0">
                          <p className="text-sm font-medium text-foreground truncate">{f.name}</p>
                          <p className="text-[11px] text-muted-foreground">{(f.size / 1024).toFixed(0)} KB</p>
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={() => removeFile(i)}
                        className="p-1 rounded hover:bg-muted text-muted-foreground hover:text-destructive transition-colors flex-shrink-0"
                      >
                        <X className="h-4 w-4" />
                      </button>
                    </div>
                  ))}
                  <p className="text-[11px] text-muted-foreground">{files.length} file{files.length !== 1 ? "s" : ""} selected</p>
                </div>
              )}
            </div>

            {/* Description */}
            <div>
              <label className="block text-sm font-medium text-foreground mb-2">Description <span className="font-normal text-muted-foreground">(optional)</span></label>
              <textarea
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                rows={3}
                className="w-full px-4 py-3 text-sm border border-input rounded-lg bg-background text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-ring/30 resize-none"
                placeholder="Brief description of the shipment contents, origin, destination..."
              />
            </div>

            {error && (
              <div className="p-3 rounded-lg bg-destructive/10 border border-destructive/20 text-xs text-destructive">
                {error}
              </div>
            )}

            {/* Info */}
            <div className="flex gap-3 p-3.5 rounded-lg bg-accent/5 border border-accent/10">
              <Info className="h-4 w-4 text-accent mt-0.5 flex-shrink-0" />
              <p className="text-xs text-muted-foreground leading-relaxed">
                Our AI will automatically extract shipment details from your invoice. You'll be notified via email if any clarification is needed.
              </p>
            </div>
          </div>

          <div className="px-6 py-4 border-t border-border bg-muted/20">
            <button
              type="submit"
              disabled={isSubmitting}
              className="w-full py-2.5 px-4 text-sm font-medium rounded-lg bg-primary text-primary-foreground hover:opacity-90 transition-opacity disabled:opacity-60"
            >
              {isSubmitting ? "Submitting..." : "Submit for Pre-Clearance"}
            </button>
          </div>
        </form>
      </div>
    </ClientLayout>
  );
};

export default NewShipment;
