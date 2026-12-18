import PortalLayout from "@/components/Portal";

export default function PatientLayout({ children }: { children: React.ReactNode }) {
  return <PortalLayout role="patient">{children}</PortalLayout>;
}
