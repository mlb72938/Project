// 由 Docker build-arg 注入（見 frontend/Dockerfile）；本機開發時為 dev / local
export const APP_VERSION: string = import.meta.env.VITE_APP_VERSION || "dev";
export const APP_SHA: string = import.meta.env.VITE_GIT_SHA || "local";
