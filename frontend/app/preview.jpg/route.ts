import { dashboardPreviewBase64 } from "../../lib/dashboardPreview";

export const dynamic = "force-static";

export function GET() {
  return new Response(Buffer.from(dashboardPreviewBase64, "base64"), {
    headers: {
      "Content-Type": "image/jpeg",
      "Cache-Control": "public, max-age=86400, immutable",
    },
  });
}
