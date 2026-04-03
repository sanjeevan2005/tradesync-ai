export interface ShipmentRequest {
  id: string;
  smeEmail: string;
  type: "Import" | "Export" | "Domestic";
  date: string;
  status: "Received" | "Clarification" | "Approved" | "Processing" | "Rejected";
  lastUpdated: string;
  riskLevel?: "Low" | "Medium" | "High";
  description?: string;
  extractedData: Record<string, string>;
  timeline: { time: string; event: string }[];
  aiMessages: string[];
  validationFlags?: string[];
  value?: number;
  corridor?: string;
}

export const mockShipments: ShipmentRequest[] = [
  {
    id: "TS-2026-0041",
    smeEmail: "ops@acmetrading.com",
    type: "Import",
    date: "2026-04-01",
    status: "Approved",
    lastUpdated: "2026-04-02 14:30",
    riskLevel: "Low",
    description: "Electronic components from Shenzhen",
    value: 18500,
    corridor: "CN → AE",
    extractedData: {
      "Consignee": "Acme Trading LLC",
      "Origin": "Shenzhen, China",
      "HS Code": "8542.31",
      "Weight": "240 kg",
      "Declared Value": "USD 18,500",
      "Incoterms": "FOB",
    },
    timeline: [
      { time: "2026-04-01 09:12", event: "Invoice received via email" },
      { time: "2026-04-01 09:14", event: "AI extraction completed" },
      { time: "2026-04-01 10:00", event: "Validation passed" },
      { time: "2026-04-02 14:30", event: "Pre-clearance approved" },
    ],
    aiMessages: ["All fields validated. No issues found."],
  },
  {
    id: "TS-2026-0042",
    smeEmail: "logistics@brightfoods.ae",
    type: "Import",
    date: "2026-04-01",
    status: "Clarification",
    lastUpdated: "2026-04-02 11:15",
    riskLevel: "Medium",
    description: "Frozen food products from Thailand",
    value: 8200,
    corridor: "TH → AE",
    extractedData: {
      "Consignee": "Bright Foods FZE",
      "Origin": "Bangkok, Thailand",
      "HS Code": "0207.14",
      "Weight": "—",
      "Declared Value": "USD 8,200",
      "Incoterms": "CIF",
    },
    timeline: [
      { time: "2026-04-01 08:45", event: "Invoice received via email" },
      { time: "2026-04-01 08:47", event: "AI extraction completed" },
      { time: "2026-04-01 09:30", event: "Missing field: Weight" },
      { time: "2026-04-02 11:15", event: "Clarification requested from client" },
    ],
    aiMessages: [
      "Missing field detected: Gross Weight is not present on invoice.",
      "Clarification email sent to logistics@brightfoods.ae",
    ],
    validationFlags: ["Missing gross weight", "Requires phytosanitary certificate"],
  },
  {
    id: "TS-2026-0043",
    smeEmail: "admin@gulfsteel.com",
    type: "Export",
    date: "2026-03-31",
    status: "Received",
    lastUpdated: "2026-03-31 16:00",
    riskLevel: "Low",
    description: "Steel rebar to Oman",
    value: 45000,
    corridor: "AE → OM",
    extractedData: {
      "Shipper": "Gulf Steel Industries",
      "Destination": "Muscat, Oman",
      "HS Code": "7214.20",
      "Weight": "12,000 kg",
      "Declared Value": "USD 45,000",
      "Incoterms": "CFR",
    },
    timeline: [
      { time: "2026-03-31 15:50", event: "Invoice received via email" },
      { time: "2026-03-31 16:00", event: "AI extraction completed" },
    ],
    aiMessages: ["Extraction complete. Awaiting agent review."],
  },
  {
    id: "TS-2026-0044",
    smeEmail: "ops@acmetrading.com",
    type: "Domestic",
    date: "2026-03-30",
    status: "Processing",
    lastUpdated: "2026-04-01 09:00",
    riskLevel: "Low",
    description: "Warehouse transfer — Dubai to Abu Dhabi",
    value: 8700,
    corridor: "AE → AE",
    extractedData: {
      "Sender": "Acme Trading LLC — Dubai",
      "Receiver": "Acme Trading LLC — Abu Dhabi",
      "Items": "Mixed consumer electronics",
      "Weight": "860 kg",
      "Declared Value": "AED 32,000",
    },
    timeline: [
      { time: "2026-03-30 10:00", event: "Invoice received via email" },
      { time: "2026-03-30 10:02", event: "AI extraction completed" },
      { time: "2026-04-01 09:00", event: "Processing by agent" },
    ],
    aiMessages: ["Domestic shipment — simplified processing applied."],
  },
  {
    id: "TS-2026-0045",
    smeEmail: "imports@novaretail.com",
    type: "Import",
    date: "2026-04-02",
    status: "Clarification",
    lastUpdated: "2026-04-03 08:20",
    riskLevel: "High",
    description: "Cosmetics and personal care from South Korea",
    value: 62000,
    corridor: "KR → AE",
    extractedData: {
      "Consignee": "Nova Retail Group",
      "Origin": "Seoul, South Korea",
      "HS Code": "3304.99",
      "Weight": "520 kg",
      "Declared Value": "USD 62,000",
      "Incoterms": "DDP",
    },
    timeline: [
      { time: "2026-04-02 07:30", event: "Invoice received via email" },
      { time: "2026-04-02 07:32", event: "AI extraction completed" },
      { time: "2026-04-02 08:00", event: "High value flagged" },
      { time: "2026-04-03 08:20", event: "Clarification: Certificate of conformity required" },
    ],
    aiMessages: [
      "High declared value for cosmetics — flagged for review.",
      "Certificate of conformity not attached. Requested from client.",
    ],
    validationFlags: ["High declared value", "Missing certificate of conformity", "Restricted goods category"],
  },
  {
    id: "TS-2026-0046",
    smeEmail: "logistics@brightfoods.ae",
    type: "Export",
    date: "2026-04-02",
    status: "Approved",
    lastUpdated: "2026-04-03 10:00",
    riskLevel: "Low",
    description: "Dates and dried fruits to EU",
    value: 14800,
    corridor: "AE → NL",
    extractedData: {
      "Shipper": "Bright Foods FZE",
      "Destination": "Rotterdam, Netherlands",
      "HS Code": "0804.10",
      "Weight": "3,200 kg",
      "Declared Value": "USD 14,800",
      "Incoterms": "FOB",
    },
    timeline: [
      { time: "2026-04-02 06:00", event: "Invoice received via email" },
      { time: "2026-04-02 06:02", event: "AI extraction completed" },
      { time: "2026-04-02 07:00", event: "Validation passed" },
      { time: "2026-04-03 10:00", event: "Pre-clearance approved" },
    ],
    aiMessages: ["All fields validated. Export documentation complete."],
  },
  {
    id: "TS-2026-0047",
    smeEmail: "trade@meridianlogistics.com",
    type: "Import",
    date: "2026-04-03",
    status: "Rejected",
    lastUpdated: "2026-04-03 12:00",
    riskLevel: "High",
    description: "Pharmaceutical raw materials from India",
    value: 124000,
    corridor: "IN → AE",
    extractedData: {
      "Consignee": "Meridian Logistics FZE",
      "Origin": "Mumbai, India",
      "HS Code": "2941.90",
      "Weight": "180 kg",
      "Declared Value": "USD 124,000",
      "Incoterms": "CIF",
    },
    timeline: [
      { time: "2026-04-03 08:00", event: "Invoice received via email" },
      { time: "2026-04-03 08:02", event: "AI extraction completed" },
      { time: "2026-04-03 09:00", event: "Multiple flags raised" },
      { time: "2026-04-03 12:00", event: "Rejected — incomplete documentation" },
    ],
    aiMessages: [
      "Controlled substance category detected. Import license required.",
      "Missing: Drug import permit, Certificate of Analysis, GMP certificate.",
    ],
    validationFlags: ["Controlled substance", "Missing import license", "Missing CoA", "Missing GMP certificate"],
  },
  {
    id: "TS-2026-0048",
    smeEmail: "ops@acmetrading.com",
    type: "Export",
    date: "2026-04-03",
    status: "Received",
    lastUpdated: "2026-04-03 14:00",
    riskLevel: "Low",
    description: "Textiles and garments to UK",
    value: 22300,
    corridor: "AE → GB",
    extractedData: {
      "Shipper": "Acme Trading LLC",
      "Destination": "London, United Kingdom",
      "HS Code": "6109.10",
      "Weight": "1,400 kg",
      "Declared Value": "USD 22,300",
      "Incoterms": "DAP",
    },
    timeline: [
      { time: "2026-04-03 13:45", event: "Invoice received via email" },
      { time: "2026-04-03 14:00", event: "AI extraction completed" },
    ],
    aiMessages: ["Extraction complete. Pending agent review."],
  },
];

export const weeklyVolumeData = [
  { day: "Mon", sent: 12, approved: 8, rejected: 1 },
  { day: "Tue", sent: 15, approved: 10, rejected: 2 },
  { day: "Wed", sent: 9, approved: 7, rejected: 0 },
  { day: "Thu", sent: 18, approved: 12, rejected: 3 },
  { day: "Fri", sent: 14, approved: 9, rejected: 1 },
  { day: "Sat", sent: 6, approved: 4, rejected: 0 },
  { day: "Sun", sent: 3, approved: 2, rejected: 0 },
];

export const monthlyTrendData = [
  { month: "Oct", volume: 42, value: 320000 },
  { month: "Nov", volume: 58, value: 480000 },
  { month: "Dec", volume: 45, value: 390000 },
  { month: "Jan", volume: 67, value: 560000 },
  { month: "Feb", volume: 72, value: 610000 },
  { month: "Mar", volume: 85, value: 720000 },
  { month: "Apr", volume: 34, value: 280000 },
];

export const corridorData = [
  { corridor: "CN → AE", count: 28, value: 420000 },
  { corridor: "TH → AE", count: 15, value: 180000 },
  { corridor: "AE → NL", count: 12, value: 210000 },
  { corridor: "AE → OM", count: 9, value: 165000 },
  { corridor: "IN → AE", count: 8, value: 340000 },
  { corridor: "KR → AE", count: 6, value: 190000 },
];

export const activityLogs = [
  { time: "2026-04-03 14:00", event: "Invoice received from ops@acmetrading.com for TS-2026-0048", type: "info" as const },
  { time: "2026-04-03 12:00", event: "Shipment TS-2026-0047 rejected — incomplete documentation", type: "warning" as const },
  { time: "2026-04-03 08:20", event: "Clarification requested for TS-2026-0045", type: "warning" as const },
  { time: "2026-04-03 10:00", event: "Shipment TS-2026-0046 approved", type: "success" as const },
  { time: "2026-04-02 14:30", event: "Shipment TS-2026-0041 approved", type: "success" as const },
  { time: "2026-04-02 11:15", event: "Clarification sent for TS-2026-0042 — missing weight", type: "warning" as const },
  { time: "2026-04-01 09:12", event: "Invoice received from ops@acmetrading.com", type: "info" as const },
  { time: "2026-04-01 09:00", event: "Agent processing TS-2026-0044", type: "info" as const },
  { time: "2026-03-31 16:00", event: "Invoice received from admin@gulfsteel.com", type: "info" as const },
  { time: "2026-03-31 15:50", event: "New export shipment submitted by Gulf Steel", type: "info" as const },
  { time: "2026-03-30 10:02", event: "AI extraction completed for TS-2026-0044", type: "info" as const },
  { time: "2026-03-30 10:00", event: "Invoice received from ops@acmetrading.com", type: "info" as const },
];
