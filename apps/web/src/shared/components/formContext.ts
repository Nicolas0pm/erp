import { createContext, useContext } from 'react';

/** Un MasterForm en solo lectura (sin permiso `edit`) hace que todos sus campos lo sean. */
export const ReadOnlyContext = createContext(false);
export const useFormReadOnly = () => useContext(ReadOnlyContext);
