import { HomeScreen } from "@/features/auth/components/home-screen";
import { requireUser } from "@/features/auth/current-user";

export default async function HomePage() {
  const user = await requireUser();
  return <HomeScreen user={user} />;
}
