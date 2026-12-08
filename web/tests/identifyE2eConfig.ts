const basePort = Number(process.env.E2E_PORT ?? 4173);
export const IDENTIFY_E2E_PORT = Number(process.env.E2E_IDENTIFY_PORT ?? basePort + 1);
export const IDENTIFY_E2E_URL = `http://127.0.0.1:${IDENTIFY_E2E_PORT}/MicroRhodoDB/site/`;
export const MOCK_IDENTIFY_ORIGIN = "https://identify.example.test";
