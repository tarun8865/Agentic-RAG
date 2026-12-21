import { Component, type ErrorInfo, type ReactNode } from "react";
import { AlertTriangle, RotateCcw } from "lucide-react";

import { Button } from "@/components/ui/button";

interface ErrorBoundaryProps {
  children: ReactNode;
}

interface ErrorBoundaryState {
  hasError: boolean;
  errorMessage: string;
}

export class ErrorBoundary extends Component<
  ErrorBoundaryProps,
  ErrorBoundaryState
> {
  state: ErrorBoundaryState = {
    hasError: false,
    errorMessage: "",
  };

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return {
      hasError: true,
      errorMessage: error.message || "Unexpected rendering error.",
    };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("Nexus AI UI ErrorBoundary caught an error:", error, info);
  }

  private handleReset = () => {
    this.setState({ hasError: false, errorMessage: "" });
  };

  render() {
    if (this.state.hasError) {
      return (
        <div className="flex min-h-dvh items-center justify-center bg-app p-4 sm:p-6">
          <div className="w-full max-w-md rounded-lg border border-border bg-surface p-5 sm:p-6">
            <div className="mb-3 flex items-center gap-2.5 text-status-err">
              <AlertTriangle className="h-5 w-5" />
              <h1 className="text-sm font-semibold text-fg">
                Something went wrong
              </h1>
            </div>
            <p className="mb-4 text-[13px] leading-relaxed text-fg-muted">
              {this.state.errorMessage}
            </p>
            <div className="flex flex-wrap items-center gap-2">
              <Button size="sm" onClick={this.handleReset}>
                <RotateCcw className="h-3.5 w-3.5" />
                Try again
              </Button>
              <Button
                size="sm"
                variant="outline"
                onClick={() => window.location.reload()}
              >
                Reload page
              </Button>
            </div>
          </div>
        </div>
      );
    }

    return this.props.children;
  }
}
