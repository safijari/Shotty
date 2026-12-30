import {
  ButtonItem,
  definePlugin,
  DialogButton,
  Menu,
  MenuItem,
  PanelSection,
  PanelSectionRow,
  Router,
  ServerAPI,
  showContextMenu,
  staticClasses,
} from "decky-frontend-lib";
import { VFC, useState } from "react";
import { HiOutlineCamera } from "react-icons/hi";
import logo from "../assets/logo.png";

const Content: VFC<{ serverAPI: ServerAPI }> = ({ serverAPI }) => {
  const [buttonEnabled, setButtonEnabled] = useState<boolean>(true);
  const [feedbackText, setFeedbackText] = useState<string>("");

  const onClick = async () => {
    setButtonEnabled(false);
    setFeedbackText("Aggregating...");
    let store: any = window.appStore;
    const result = await serverAPI.callPluginMethod(
      "aggregate_all", { allapps: store.allApps.map((i: any) => [i.appid, i.display_name])});
    if (result.result >= 0) {
      setFeedbackText("Copied " + result.result + " files");
    } else {
      setFeedbackText("Something went wrong during aggregation. Please check logs.");
    }
    setButtonEnabled(true);
  };

  console.log("router");
  console.log(Router);

  return (
    <PanelSection title="Panel Section">
      <PanelSectionRow>
        <ButtonItem layout="below" onClick={onClick} disabled={!buttonEnabled}>Aggregate!</ButtonItem>
      </PanelSectionRow>
      <PanelSectionRow>
        <div>{feedbackText}</div>
      </PanelSectionRow>
    </PanelSection>
  );
};

export default definePlugin((serverApi: ServerAPI) => {
  let store: any = window.appStore;
  serverApi.callPluginMethod("set_id_map_fronend", {allapps: store.allApps.map((i: any) => [i.appid, i.display_name])});
  let screenshot_register = window.SteamClient.GameSessions.RegisterForScreenshotNotification(async (data: any) => {
    console.log(data);
    // Steam now emits "started" before the file exists, then "written", and "deleted".
    // Older clients omitted strOperation and only notified after the file was written.
    if (data?.strOperation && data.strOperation !== "written") {
      return;
    }
    const details = data?.details ?? {};
    const appId =
      (typeof data?.unAppID === "number" && data.unAppID > 0 ? data.unAppID : 0) ||
      (typeof details.nAppID === "number" && details.nAppID > 0 ? details.nAppID : 0);
    const url = typeof details.strUrl === "string" ? details.strUrl : "";
    let res = await serverApi.callPluginMethod("copy_screenshot", { app_id: appId, url: url });
    if (!res?.result) {
      await serverApi.toaster.toast({
        title: "Shotty",
        body: "Failed to symlink screenshot",
        duration: 1000,
        critical: true
      })
    }
  });

  return {
    title: <div className={staticClasses.Title}>Screentshot Aggregator</div>,
    content: <Content serverAPI={serverApi} />,
    icon: <HiOutlineCamera />,
    onDismount() {
      screenshot_register.unregister();
    },
  };
});
