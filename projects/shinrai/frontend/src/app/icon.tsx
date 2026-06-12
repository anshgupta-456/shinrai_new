import { ImageResponse } from "next/og";

export const size = { width: 32, height: 32 };
export const contentType = "image/png";

// Favicon — terracotta monogram on cream (the hanko 信 lives only in the dock launcher).
export default function Icon() {
    return new ImageResponse(
        (
            <div
                style={{
                    width: "100%",
                    height: "100%",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    background: "#faf6f0",
                }}
            >
                <div
                    style={{
                        width: 28,
                        height: 28,
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "center",
                        border: "2px solid #c45c3e",
                        borderRadius: 9999,
                        color: "#c45c3e",
                        fontSize: 15,
                        fontWeight: 700,
                    }}
                >
                    S
                </div>
            </div>
        ),
        { ...size },
    );
}
