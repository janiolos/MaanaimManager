import { Component, type ErrorInfo, type ReactNode } from "react";

interface Props {
  children: ReactNode;
}

interface State {
  hasError: boolean;
  errorMessage: string;
}

export class ErrorBoundary extends Component<Props, State> {
  state: State = { hasError: false, errorMessage: "" };

  static getDerivedStateFromError(error: Error): State {
    return { hasError: true, errorMessage: error.message || "Erro inesperado na interface." };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error("ErrorBoundary capturou erro de renderização:", error, info.componentStack);
  }

  private handleReload = (): void => {
    this.setState({ hasError: false, errorMessage: "" });
    window.location.assign("/");
  };

  render(): ReactNode {
    if (this.state.hasError) {
      return (
        <div className="min-h-screen flex items-center justify-center bg-mm-bg p-6">
          <div className="max-w-md w-full rounded-lg border bg-white p-6 shadow-sm space-y-4 text-center">
            <h1 className="text-lg font-semibold text-mm-primary">Algo deu errado</h1>
            <p className="text-sm text-mm-muted">
              Ocorreu um erro inesperado ao renderizar esta tela. Nenhum dado foi perdido.
            </p>
            {this.state.errorMessage && (
              <p className="text-xs font-mono text-mm-danger bg-mm-bg p-2 rounded break-words">
                {this.state.errorMessage}
              </p>
            )}
            <div className="flex justify-center gap-2">
              <button
                type="button"
                onClick={() => this.setState({ hasError: false, errorMessage: "" })}
                className="px-4 py-2 text-sm rounded border hover:bg-mm-bg"
              >
                Tentar novamente
              </button>
              <button
                type="button"
                onClick={this.handleReload}
                className="px-4 py-2 text-sm rounded bg-mm-primary text-white hover:opacity-90"
              >
                Voltar ao início
              </button>
            </div>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}
