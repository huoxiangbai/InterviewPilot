import UtilitySidebar from "@/components/sidebar/UtilitySidebar";
import { CapabilityAccessProvider } from "@/components/access/CapabilityAccessContext";
import CapabilityGate from "@/components/access/CapabilityGate";
import ProductRouteGate from "@/components/product/ProductRouteGate";

export default function UtilityLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <CapabilityAccessProvider>
      <div className="flex h-screen overflow-hidden">
        <UtilitySidebar />
        <main className="flex-1 overflow-hidden bg-[var(--background)]">
          <ProductRouteGate>
            <CapabilityGate>{children}</CapabilityGate>
          </ProductRouteGate>
        </main>
      </div>
    </CapabilityAccessProvider>
  );
}
