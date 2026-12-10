import React from "react";

interface State {
  hasError: boolean;
  message: string;
}

export class ErrorBoundary extends React.Component<{ children: React.ReactNode }, State> {
  state: State = { hasError: false, message: "" };

  static getDerivedStateFromError(error: Error): State {
    return { hasError: true, message: error.message || "Unexpected rendering error" };
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="error-banner" role="alert">
          <h2 className="section-heading">Something went wrong in this view</h2>
          <p>{this.state.message}</p>
          <div className="row mt-sm">
            <button
              type="button"
              className="btn"
              onClick={() => this.setState({ hasError: false, message: "" })}
            >
              Try again
            </button>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => window.location.reload()}
            >
              Reload page
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}
