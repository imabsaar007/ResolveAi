import type {Metadata} from "next";
import "./globals.css";
export const metadata:Metadata={title:"ResolveAI — Operations workspace",description:"Local-first customer operations platform"};
export default function Layout({children}:{children:React.ReactNode}){
 return <html lang="en"><body>{children}</body></html>
}
