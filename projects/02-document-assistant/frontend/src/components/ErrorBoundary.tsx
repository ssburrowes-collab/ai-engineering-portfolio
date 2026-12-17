import React from "react";

interface Props {
  children: React.ReactNode;
}

interface State {
  hasError: boolean;
  message: string;
}

export class ErrorBoundary extends React.Component<Props, State> {
  constructor(props: Props) {
    super(props);
    this.state = { hasError: false, message: "" };
  }

  static getDerivedStateFromError(error: Error): State {
    return { hasError: true, message: error?.message || "Unexpected UI error" };
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="error-banner" role="alert">
          <div>
            <h2 className="section-heading" style={{ margin: "0 0 4px", fontSize: 17 }}>
              Something went wrong
            </h2>
            <p style={{ margin: 0 }}>{this.state.message}</p>
          </div>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => this.setState({ hasError: false, message: "" })}
          >
            Dismiss
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}
