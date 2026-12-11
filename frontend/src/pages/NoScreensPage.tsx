import { LockKeyhole } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useLogout } from "@/hooks/useAuth";

// Home (App.tsx) la pinta en `/` cuando el menu del usuario no tiene ninguna
// hoja: ni Dashboard ni otra pantalla. No redirige a ninguna parte (un
// redireccionamiento a `/` haria bucle); «Recargar» sirve para cuando un error de
// red dejo los permisos sin cargar, y «Cerrar sesion» para entrar con otra cuenta.
export default function NoScreensPage() {
  const logout = useLogout();

  return (
    <div className="flex flex-col items-center justify-center min-h-[60vh] gap-4 px-4 text-center">
      <LockKeyhole className="w-16 h-16 text-slate-400" />
      <h1 className="text-2xl font-bold text-gray-900">
        Tu usuario no tiene pantallas habilitadas.
      </h1>
      <p className="text-gray-500 max-w-md">Pide acceso al administrador.</p>
      <div className="flex flex-col sm:flex-row gap-2 w-full sm:w-auto max-w-xs sm:max-w-none">
        <Button
          onClick={() => window.location.reload()}
          className="bg-emerald-600 hover:bg-emerald-700 w-full sm:w-auto"
        >
          Recargar
        </Button>
        <Button variant="outline" onClick={logout} className="w-full sm:w-auto">
          Cerrar sesión
        </Button>
      </div>
    </div>
  );
}
