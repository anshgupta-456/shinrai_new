import { redirect } from "next/navigation";

export default function FactoryUnauthenticatedRoute() {
    redirect("/login?next=/factory");
}
