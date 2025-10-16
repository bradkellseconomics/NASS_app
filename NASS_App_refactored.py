import tkinter as tk
from tkinter import messagebox
import threading
import os
import json
from datetime import datetime
from dotenv import load_dotenv
import requests
import pandas as pd


class NASSApp:
    """Refactored NASS QuickStats tkinter app.

    - Loads API key from .env (NASS_API_KEY).
    - Keeps application state on the instance instead of module globals.
    - Uses app.after to schedule GUI updates from worker threads.
    - Preserves original behavior: fetch crops, fetch parameters, fetch data, assign regions, process data.
    """

    def __init__(self, root):
        self.root = root
        self.root.title("NASS Crop Selection (refactor)")

        load_dotenv()
        self.api_key = os.getenv('NASS_API_KEY', '')
        if isinstance(self.api_key, str):
            self.api_key = self.api_key.strip().strip("'\"")

        self.base_url = 'https://quickstats.nass.usda.gov/api/api_GET/'

        # ensure output directories exist
        self.outputs_dir = 'outputs'
        self.outputs_raw_dir = os.path.join(self.outputs_dir, 'raw')
        self.outputs_processed_dir = os.path.join(self.outputs_dir, 'processed')
        try:
            os.makedirs(self.outputs_raw_dir, exist_ok=True)
            os.makedirs(self.outputs_processed_dir, exist_ok=True)
        except Exception:
            pass

        # state
        self.selected_crop = None
        self.selected_parameters = []
        self.df = None
        self.region_names = {}
        self.regions_states_df = None

        # UI
        self.build_ui()

        if not self.api_key:
            messagebox.showwarning("NASS API key missing",
                                   "No NASS_API_KEY found in .env. Add it to enable API calls.")
            # disable API-related controls
            self.set_api_controls_state('disabled')

    def build_ui(self):
        # Buttons and widgets
        self.fetch_button = tk.Button(self.root, text="Fetch Crops", command=self.fetch_crops)
        self.fetch_button.pack()

        self.crop_listbox = tk.Listbox(self.root, width=50)
        self.crop_listbox.pack()

        self.select_button = tk.Button(self.root, text="Select Crop", command=self.select_crop)
        self.select_button.pack()

        self.parameter_listbox = tk.Listbox(self.root, selectmode=tk.MULTIPLE, width=50)
        self.parameter_listbox.pack()

        self.select_parameters_button = tk.Button(self.root, text="Select Parameters", command=self.select_parameters)
        self.select_parameters_button.pack()

        self.fetch_data_button = tk.Button(self.root, text="Fetch and Store Data", command=self.fetch_and_store_data)
        self.fetch_data_button.pack()

        self.process_data_by_region_button = tk.Button(self.root, text="Process Data by Region", command=lambda: self.process_data('region'))
        self.process_data_by_region_button.pack()

        self.process_data_by_state_button = tk.Button(self.root, text="Process Data by State Level", command=lambda: self.process_data('state_name'))
        self.process_data_by_state_button.pack()

        self.greeting_label = tk.Label(self.root, text="")
        self.greeting_label.pack()

        self.loading_label = tk.Label(self.root, text="Fetching and processing data...")

    def set_api_controls_state(self, state):
        for w in [self.fetch_button, self.select_button, self.select_parameters_button, self.fetch_data_button]:
            try:
                w.config(state=state)
            except Exception:
                pass

    def fetch_crops(self):
        if not self.api_key:
            messagebox.showwarning("Missing key", "Add NASS_API_KEY to .env to fetch crops")
            return

        params = {
            'key': self.api_key,
            'source_desc': 'SURVEY',
            'reference_period_desc': 'YEAR',
            'year': ['2021'],
            'agg_level_desc': 'NATIONAL',
            'format': 'JSON'
        }

        try:
            resp = requests.get(self.base_url, params=params, timeout=60)
            resp.raise_for_status()
            data = resp.json()
            crops = sorted({r['commodity_desc'] for r in data.get('data', [])})
            self.crop_listbox.delete(0, tk.END)
            for c in crops:
                self.crop_listbox.insert(tk.END, c)
        except Exception as e:
            messagebox.showerror("Fetch Crops Failed", str(e))

    def select_crop(self):
        sel = self.crop_listbox.curselection()
        if not sel:
            return
        self.selected_crop = self.crop_listbox.get(sel[0])
        self.greeting_label.config(text=f"You selected: {self.selected_crop}")
        # fetch parameters for the crop
        self.fetch_parameters()

    def fetch_parameters(self):
        if not self.api_key:
            messagebox.showwarning("Missing key", "Add NASS_API_KEY to .env to fetch parameters")
            return
        if not self.selected_crop:
            return

        params = {
            'key': self.api_key,
            'source_desc': 'SURVEY',
            'commodity_desc': self.selected_crop,
            'reference_period_desc': 'YEAR',
            'year': ['2021'],
            'agg_level_desc': 'STATE',
            'format': 'JSON'
        }

        try:
            resp = requests.get(self.base_url, params=params, timeout=60)
            resp.raise_for_status()
            data = resp.json()
            shorts = sorted({r['short_desc'] for r in data.get('data', [])})
            self.parameter_listbox.delete(0, tk.END)
            for s in shorts:
                self.parameter_listbox.insert(tk.END, s)
        except Exception as e:
            messagebox.showerror("Fetch Parameters Failed", str(e))

    def select_parameters(self):
        sel = self.parameter_listbox.curselection()
        self.selected_parameters = [self.parameter_listbox.get(i) for i in sel]
        self.greeting_label.config(text=f"You selected: {self.selected_crop} - {', '.join(self.selected_parameters)}")

    def fetch_and_store_data(self):
        if not self.api_key:
            messagebox.showwarning("Missing key", "Add NASS_API_KEY to .env to fetch data")
            return
        if not (self.selected_crop and self.selected_parameters):
            messagebox.showinfo("Select parameters", "Please select a crop and at least one parameter")
            return

        # disable controls and show loading
        self.set_api_controls_state('disabled')
        self.loading_label.pack()

        thread = threading.Thread(target=self._worker_fetch)
        thread.start()

    def _worker_fetch(self):
        params = {
            'key': self.api_key,
            'source_desc': 'SURVEY',
            'short_desc': self.selected_parameters,
            'commodity_desc': self.selected_crop,
            'reference_period_desc': 'YEAR',
            'year': ['2017','2018','2019','2020','2021'],
            'agg_level_desc': ['NATIONAL', 'STATE'],
            'format': 'JSON'
        }
        try:
            resp = requests.get(self.base_url, params=params, timeout=120)
            resp.raise_for_status()
            data = resp.json().get('data', [])
            self.df = pd.DataFrame(data)

            # Save a timestamped raw copy of the downloaded data (JSON + CSV) for reproducibility/debug
            try:
                ts = datetime.utcnow().strftime('%Y%m%dT%H%M%SZ')
                json_fname = os.path.join(self.outputs_raw_dir, f'raw_nass_data_{ts}.json')
                csv_fname = os.path.join(self.outputs_raw_dir, f'raw_nass_data_{ts}.csv')
                with open(json_fname, 'w', encoding='utf-8') as jf:
                    json.dump(data, jf, ensure_ascii=False, indent=2)
                # Only attempt CSV if DataFrame has data
                if not self.df.empty:
                    self.df.to_csv(csv_fname, index=False)
                print(f"Saved raw data to {json_fname} and {csv_fname}")
            except Exception as e:
                print("Warning: failed to save raw data copy:", e)
            # schedule UI update on main thread
            self.root.after(0, self._after_fetch_success)
        except Exception as e:
            self.root.after(0, lambda: messagebox.showerror("Fetch Failed", str(e)))
            self.root.after(0, lambda: self.set_api_controls_state('normal'))
            self.root.after(0, lambda: self.loading_label.pack_forget())

    def _after_fetch_success(self):
        self.loading_label.pack_forget()
        self.set_api_controls_state('normal')
        if self.df is not None:
            self.show_unique_states()

    def show_unique_states(self):
        # similar UI as original but simplified
        if self.df is None:
            return
        unique_states = (
            self.df[self.df['agg_level_desc'] == 'STATE']['state_name']
            .dropna()
            .unique()
        )
        unique_states = sorted(unique_states.tolist())
        # Create a full assignment window similar to the original app
        region_assignment_window = tk.Toplevel(self.root)
        region_assignment_window.title("Unique States and Region Assignment")

        # Label for displaying unique states
        states_text = "\n".join(unique_states)
        states_label = tk.Label(region_assignment_window, text="Unique States:\n" + states_text)
        states_label.grid(row=0, column=0, sticky='w')

        # Frame to hold the assignment widgets with scrollbar
        assignment_frame = tk.Frame(region_assignment_window)
        assignment_frame.grid(row=1, column=0, sticky='nsew')

        canvas = tk.Canvas(assignment_frame)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar = tk.Scrollbar(assignment_frame, orient=tk.VERTICAL, command=canvas.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        canvas.config(yscrollcommand=scrollbar.set)

        assignment_content = tk.Frame(canvas)
        canvas.create_window((0, 0), window=assignment_content, anchor=tk.NW)

        # Update scrollregion when content resizes
        def _on_configure(event):
            canvas.configure(scrollregion=canvas.bbox(tk.ALL))
        assignment_content.bind('<Configure>', _on_configure)

        # Bind mouse wheel to this canvas only
        def _on_mousewheel(event):
            canvas.yview_scroll(int(-1 * (event.delta / 120)), 'units')
        canvas.bind('<MouseWheel>', _on_mousewheel)

        # Create drop-down menus for region assignment
        region_assignment = {}
        for i, state in enumerate(unique_states):
            label = tk.Label(assignment_content, text=f"Assign region for {state}:")
            label.grid(row=i, column=0, sticky='w')
            region_assignment[state] = tk.StringVar()
            region_assignment[state].set("1")
            region_menu = tk.OptionMenu(assignment_content, region_assignment[state], *range(1, 11))
            region_menu.grid(row=i, column=1, sticky='w')

        confirm_button = tk.Button(region_assignment_window, text="Confirm", command=lambda: self.assign_region_names(region_assignment))
        confirm_button.grid(row=2 + len(unique_states), column=0, columnspan=2)

        # initial scrollregion
        canvas.config(scrollregion=canvas.bbox(tk.ALL))


    def process_data(self, agg_level):
        if self.df is None:
            messagebox.showinfo("No data", "Fetch data before processing")
            return

        if agg_level == 'region' and (self.df is None or 'region' not in self.df.columns):
            messagebox.showinfo("Assign regions", "Please assign regions before processing by region.")
            return

        processed_df = self.df.copy()
        # create cleaned numeric column while preserving original Value
        processed_df['Contains_D'] = processed_df['Value'].astype(str).str.contains(r'\(D\)')
        processed_df['Value_clean'] = processed_df['Value'].astype(str).str.replace(',', '', regex=True)
        # remove only non-numeric except dot and minus
        processed_df['Value_clean'] = processed_df['Value_clean'].str.replace(r"[^0-9.-]", '', regex=True)
        processed_df['Value_num'] = pd.to_numeric(processed_df['Value_clean'], errors='coerce')

        required_cols = {agg_level, 'short_desc', 'Value'}
        if not required_cols.issubset(set(processed_df.columns)):
            messagebox.showerror("Missing columns", f"Data missing required columns: {required_cols}")
            return

        sum_value_df = processed_df.pivot_table(index=agg_level, columns='short_desc', values='Value_num', aggfunc='sum', fill_value=0)
        count_df = processed_df.pivot_table(index=agg_level, columns='short_desc', values='Value_num', aggfunc='count', fill_value=0)
        contains_d_count = processed_df.pivot_table(index=agg_level, columns='short_desc', values='Contains_D', aggfunc='sum', fill_value=0)

        # Move US TOTAL out for all three, compute totals, then re-append
        def _pull_us_total(df):
            if 'US TOTAL' in df.index:
                row = df.loc['US TOTAL']
                df = df.drop('US TOTAL')
                return df, row
            return df, None

        sum_value_df, us_total_sum = _pull_us_total(sum_value_df)
        count_df, us_total_count = _pull_us_total(count_df)
        contains_d_count, us_total_d = _pull_us_total(contains_d_count)

        # Compute total rows (sum across index) for each metric
        def _total_row(df):
            r = df.sum()
            out = pd.DataFrame([r])
            out.index = [f"{agg_level} TOTAL"]
            return out

        sum_value_df = pd.concat([sum_value_df, _total_row(sum_value_df)], axis=0)
        count_df = pd.concat([count_df, _total_row(count_df)], axis=0)
        contains_d_count = pd.concat([contains_d_count, _total_row(contains_d_count)], axis=0)

        # Re-append US TOTAL rows if present
        def _append_us_total(df, row):
            if row is None:
                return df
            rdf = pd.DataFrame([row])
            rdf.index = ['US TOTAL']
            return pd.concat([df, rdf], axis=0)

        sum_value_df = _append_us_total(sum_value_df, us_total_sum)
        count_df = _append_us_total(count_df, us_total_count)
        contains_d_count = _append_us_total(contains_d_count, us_total_d)

        # Combine into one wide table with clear suffixes
        combined = pd.concat([
            sum_value_df.add_suffix('_sum'),
            count_df.add_suffix('_count'),
            contains_d_count.add_suffix('_withheld')
        ], axis=1)

        # Write single file
        base = f"{agg_level}_processed_refactor"
        fname = os.path.join(self.outputs_processed_dir, f"{base}.csv")
        try:
            combined.reset_index().to_csv(fname, index=False)
            messagebox.showinfo("Processing done", f"Wrote {fname}")
        except Exception as e:
            messagebox.showerror("Write failed", str(e))

    # Methods to support interactive region assignment (ported from original)
    def assign_region_names(self, region_assignment):
        """Open a dialog for naming regions after numeric assignment."""
        name_assignment_window = tk.Toplevel(self.root)
        name_assignment_window.title("Region Name Assignment")

        # Prepare region name StringVars
        self.region_names = {}
        for region_num in range(1, 11):
            label = tk.Label(name_assignment_window, text=f"Enter name for Region {region_num}:")
            label.grid(row=region_num - 1, column=0, sticky='w')
            self.region_names[region_num] = tk.StringVar()
            self.region_names[region_num].set("Other")
            entry = tk.Entry(name_assignment_window, textvariable=self.region_names[region_num])
            entry.grid(row=region_num - 1, column=1, sticky='w')

        confirm_button = tk.Button(name_assignment_window, text="Confirm", command=lambda: self.confirm_and_print_regions(region_assignment))
        confirm_button.grid(row=10, column=0, columnspan=2)

    def confirm_and_print_regions(self, region_assignment):
        # Build assigned_regions mapping state -> region number -> region name
        assigned_regions = {}
        for state, region_var in region_assignment.items():
            region = region_var.get()
            if region.isnumeric():
                assigned_regions[state] = int(region)

        # Map region numbers to region names
        region_names_mapping = {int(k): v.get() for k, v in self.region_names.items()}

        # Replace numbers with names, default to 'Other'
        for state, rnum in list(assigned_regions.items()):
            assigned_regions[state] = region_names_mapping.get(rnum, 'Other')

        # Build regions_states_df
        regions = list(sorted(set(assigned_regions.values())))
        self.regions_states_df = pd.DataFrame({'Region': regions})
        self.regions_states_df['States'] = self.regions_states_df['Region'].apply(lambda region: [s for s, ar in assigned_regions.items() if ar == region])

        # Print and save
        for state, region in assigned_regions.items():
            print(f"Assigned Region for {state}: {region}")

        # Add 'region' column to df mapping state_name -> assigned region name
        if self.df is not None and 'state_name' in self.df.columns:
            self.df['region'] = self.df['state_name'].map(assigned_regions)
            self.df.loc[self.df['agg_level_desc'] == 'NATIONAL', 'region'] = 'US TOTAL'

        print("DataFrame with Regions and States:")
        print(self.regions_states_df)
        # Persist for debug
        try:
            regions_path = os.path.join(self.outputs_processed_dir, 'regions_states_refactor.csv')
            data_with_regions_path = os.path.join(self.outputs_processed_dir, 'data_with_regions_refactor.csv')
            self.regions_states_df.to_csv(regions_path, index=False)
            self.df.to_csv(data_with_regions_path, index=False)
        except Exception:
            pass


if __name__ == '__main__':
    root = tk.Tk()
    app = NASSApp(root)
    root.mainloop()
