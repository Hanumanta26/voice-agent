import { Suspense } from "react";
import { cookies } from "next/headers";
import { publicOptions } from "@/lib/server/public-options";
import { publicCatalog } from "@/lib/server/public-catalog";
import { Tour } from "./tour";

async function Demo() {
  const [options, catalog, jar] = await Promise.all([publicOptions(), publicCatalog(), cookies()]);
  return <Tour options={options} catalog={catalog} signedIn={jar.has("vap_refresh")} />;
}

export default function Page() {
  return (
    <Suspense fallback={<p className="p-8">Loading the tour…</p>}>
      <Demo />
    </Suspense>
  );
}
