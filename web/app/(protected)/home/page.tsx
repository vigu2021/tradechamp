import { HomeScreen } from "@/features/auth/components/home-screen";
import { ProtectedPage } from "@/features/auth/components/protected-page";

export default function HomePage() {
  return <ProtectedPage>{(user) => <HomeScreen user={user} />}</ProtectedPage>;
}
