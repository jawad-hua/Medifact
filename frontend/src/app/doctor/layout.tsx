import PortalLayout from "@/components/Portal";

export default function DoctorLayout({ children }: { children: React.ReactNode }) {
  return <PortalLayout role="doctor">{children}</PortalLayout>;
}
