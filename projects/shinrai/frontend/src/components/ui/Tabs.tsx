"use client";

import { TabList, Tab } from "@astryxdesign/core/TabList";

export interface ViewTab {
    id: string;
    label: string;
}

export interface TabsProps {
    items: ViewTab[];
    selectedKey: string;
    onSelectionChange: (key: string) => void;
    className?: string;
}

/** SHINRAI tab list — Astryx TabList for view switchers. */
export function Tabs({ items, selectedKey, onSelectionChange, className }: TabsProps) {
    return (
        <TabList value={selectedKey} onChange={onSelectionChange} layout="hug" className={className}>
            {items.map((item) => (
                <Tab key={item.id} value={item.id} label={item.label} />
            ))}
        </TabList>
    );
}
