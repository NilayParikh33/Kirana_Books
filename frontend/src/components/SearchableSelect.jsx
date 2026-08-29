import React, { useMemo, useState } from "react";
import { Check, ChevronsUpDown } from "lucide-react";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from "@/components/ui/command";
import { cn } from "@/lib/utils";
import { useApp } from "@/context/AppContext";

/**
 * Type-to-search dropdown (English + Gujarati). Replaces native <select>.
 * options: { value, label, searchText? }[]
 */
export function SearchableSelect({
  value,
  onChange,
  options = [],
  placeholder,
  searchPlaceholder,
  emptyText,
  disabled,
  allowEmpty = false,
  emptyLabel,
  className,
  "data-testid": testId,
}) {
  const { t } = useApp();
  const [open, setOpen] = useState(false);
  const selected = useMemo(
    () => options.find((o) => String(o.value) === String(value ?? "")),
    [options, value],
  );

  const triggerLabel = selected?.label
    || (allowEmpty ? (placeholder || emptyLabel || "—") : (placeholder || t("searchable_placeholder")));

  return (
    <Popover open={open} onOpenChange={(next) => !disabled && setOpen(next)}>
      <PopoverTrigger asChild>
        <button
          type="button"
          disabled={disabled}
          data-testid={testId}
          className={cn(
            "flex h-12 w-full items-center justify-between rounded-lg border border-stone-300 bg-white px-3 text-sm text-left",
            !selected && "text-stone-500",
            disabled && "opacity-50 cursor-not-allowed",
            className,
          )}
        >
          <span className="truncate">{triggerLabel}</span>
          <ChevronsUpDown className="ml-2 h-4 w-4 shrink-0 opacity-50" />
        </button>
      </PopoverTrigger>
      <PopoverContent className="w-[var(--radix-popover-trigger-width)] min-w-[220px] p-0" align="start">
        <Command>
          <CommandInput placeholder={searchPlaceholder || t("type_to_search")} />
          <CommandList>
            <CommandEmpty>{emptyText || t("no_options_found")}</CommandEmpty>
            <CommandGroup>
              {allowEmpty && (
                <CommandItem
                  value="__empty__"
                  onSelect={() => { onChange(""); setOpen(false); }}
                >
                  <Check className={cn("mr-2 h-4 w-4", !value ? "opacity-100" : "opacity-0")} />
                  <span className="truncate">{emptyLabel || placeholder || "—"}</span>
                </CommandItem>
              )}
              {options.map((opt) => (
                <CommandItem
                  key={String(opt.value)}
                  value={`${opt.label} ${opt.searchText || ""} ${opt.value}`}
                  onSelect={() => { onChange(opt.value); setOpen(false); }}
                >
                  <Check className={cn("mr-2 h-4 w-4", String(value) === String(opt.value) ? "opacity-100" : "opacity-0")} />
                  <span className="truncate">{opt.label}</span>
                </CommandItem>
              ))}
            </CommandGroup>
          </CommandList>
        </Command>
      </PopoverContent>
    </Popover>
  );
}

export function catalogItemOptions(items) {
  return (items || []).map((it) => ({
    value: it.id,
    label: it.name_gu ? `${it.name_en} / ${it.name_gu}` : it.name_en,
    searchText: [it.name_en, it.name_gu, it.barcode].filter(Boolean).join(" "),
  }));
}

export function namedOptions(list, labelKey = "name") {
  return (list || []).map((row) => ({
    value: row.id,
    label: row[labelKey],
    searchText: [row.name, row.phone, row.address].filter(Boolean).join(" "),
  }));
}

export function unitOptions(units) {
  return (units || []).map((u) => ({ value: u, label: u, searchText: u }));
}
